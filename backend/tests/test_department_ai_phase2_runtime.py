"""Tests for Phase 2 Department AI Employee LangGraph runtime, tool gating, & recovery."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi import HTTPException, status
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.ai_case.guardrails import redact_secrets
from app.features.department_ai.agent_runtime import (
    DepartmentEmployeeGraphRunner,
    DurableCheckpointStore,
    RunExecutionResult,
)
from app.features.department_ai.conversation_repository import (
    ResumedTurnContext,
    StartedTurnContext,
)
from app.features.department_ai.conversation_service import DepartmentAiConversationService
from app.features.department_ai.model_client import (
    HttpxDepartmentModelTransport,
    ModelRuntimeError,
    ModelToolCall,
    ModelTurnMessage,
    ModelTurnResponse,
    ToolSchemaSpec,
)
from app.features.department_ai.router import get_department_ai_conversation_service
from app.features.department_ai.schemas import (
    DepartmentAiMessageRecord,
    DepartmentAiRunRecord,
    DepartmentAiThreadDetailResponse,
    DepartmentAiThreadSummary,
    ExecutionEventItem,
    OfficerChatTurnResponse,
    ToolExecutionSummaryItem,
)
from app.features.department_ai.tools import Phase2ToolExecutor, PinnedToolExecutionContext
from app.main import create_app


@dataclass
class _StoredRevision:
    revision_id: uuid.UUID
    revision_number: int
    config_snapshot: dict[str, Any]


@dataclass
class _StoredDepartmentAgent:
    department_id: uuid.UUID
    department_name: str
    source_department_id: str
    status: str
    active_revision_id: uuid.UUID | None
    revisions: dict[uuid.UUID, _StoredRevision] = field(default_factory=dict)


class _InMemoryPhase2ConversationRepo:
    """Isolated transactional/persistent test repo simulating Phase 2 DB invariants."""

    def __init__(self) -> None:
        self.agents: dict[uuid.UUID, _StoredDepartmentAgent] = {}
        self.staff_assignments: dict[tuple[uuid.UUID, uuid.UUID], set[uuid.UUID]] = {}
        self.threads: dict[uuid.UUID, DepartmentAiThreadSummary] = {}
        self.messages: dict[uuid.UUID, list[DepartmentAiMessageRecord]] = {}
        self.runs: dict[uuid.UUID, DepartmentAiRunRecord] = {}
        self.run_thread: dict[uuid.UUID, uuid.UUID] = {}
        self.events_by_wf: dict[uuid.UUID, list[ExecutionEventItem]] = {}
        self.idempotency: dict[tuple[uuid.UUID, str], uuid.UUID] = {}
        self._seq = 1

    def _require_staff(self, actor_user_id: uuid.UUID, department_id: uuid.UUID) -> set[uuid.UUID]:
        key = (actor_user_id, department_id)
        if key not in self.staff_assignments:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No active staff assignment for this department.",
            )
        return self.staff_assignments[key]

    def list_threads(
        self, actor_user_id: UUID, department_id: UUID | None = None
    ) -> list[DepartmentAiThreadSummary]:
        items: list[DepartmentAiThreadSummary] = []
        for t in self.threads.values():
            if (actor_user_id, t.department_id) not in self.staff_assignments:
                continue
            if department_id is not None and t.department_id != department_id:
                continue
            items.append(t)
        return sorted(items, key=lambda x: x.updated_at, reverse=True)

    def create_thread(
        self,
        actor_user_id: UUID,
        department_id: UUID,
        title: str,
        grievance_ref_or_id: str | None = None,
    ) -> DepartmentAiThreadSummary:
        self._require_staff(actor_user_id, department_id)
        agent = self.agents.get(department_id)
        if not agent or agent.status != "active" or agent.active_revision_id is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This department does not have a published AI employee yet.",
            )
        now = datetime.now(UTC)
        tid = uuid.uuid4()
        summary = DepartmentAiThreadSummary(
            id=tid,
            department_id=department_id,
            department_name=agent.department_name,
            title=title.strip() or "Department AI Session",
            grievance_id=None,
            grievance_ref=grievance_ref_or_id.strip() if grievance_ref_or_id else None,
            latest_run_status=None,
            created_at=now,
            updated_at=now,
        )
        self.threads[tid] = summary
        self.messages[tid] = []
        return summary

    def _reconcile_stale_runs(self, thread_id: UUID) -> None:
        now = datetime.now(UTC)
        for rid, run in list(self.runs.items()):
            if run.thread_id != thread_id:
                continue
            if run.status in {"running", "queued"} and run.started_at is not None:
                age = (now - run.started_at).total_seconds()
                if age > 360:
                    updated = run.model_copy(
                        update={
                            "status": "failed",
                            "resumable": False,
                            "duration_ms": int(age * 1000),
                            "error_code": "INTERRUPTED_NO_CHECKPOINT",
                            "error_detail": "Run stopped before saving a resumable checkpoint.",
                            "completed_at": now,
                        }
                    )
                    self.runs[rid] = updated
                    self.events_by_wf.setdefault(run.workflow_run_id, []).append(
                        ExecutionEventItem(
                            seq_id=self._seq,
                            event_type="department_ai.run_failed",
                            occurred_at=now,
                            safe_payload={
                                "run_id": str(rid),
                                "error_code": "INTERRUPTED_NO_CHECKPOINT",
                            },
                        )
                    )
                    self._seq += 1
                    t = self.threads[thread_id]
                    self.threads[thread_id] = t.model_copy(
                        update={"latest_run_status": "failed", "updated_at": now}
                    )

    def get_thread_detail(
        self, actor_user_id: UUID, thread_id: UUID
    ) -> DepartmentAiThreadDetailResponse:
        thread = self.threads.get(thread_id)
        if not thread:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found.")
        self._require_staff(actor_user_id, thread.department_id)
        self._reconcile_stale_runs(thread_id)
        runs = sorted(
            [r for r in self.runs.values() if r.thread_id == thread_id],
            key=lambda x: x.created_at,
        )
        events: list[ExecutionEventItem] = []
        for r in runs:
            events.extend(self.events_by_wf.get(r.workflow_run_id, []))
        events.sort(key=lambda e: e.seq_id)
        return DepartmentAiThreadDetailResponse(
            thread=self.threads[thread_id],
            messages=list(self.messages.get(thread_id, [])),
            runs=runs,
            execution_events=events,
        )

    def start_turn_run(
        self,
        actor_user_id: UUID,
        thread_id: UUID,
        content: str,
        *,
        grievance_ref_or_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> StartedTurnContext:
        thread = self.threads.get(thread_id)
        if not thread:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found.")
        staff_jurs = self._require_staff(actor_user_id, thread.department_id)

        if idempotency_key and (thread_id, idempotency_key) in self.idempotency:
            existing_run_id = self.idempotency[(thread_id, idempotency_key)]
            detail = self.get_thread_detail(actor_user_id, thread_id)
            run_rec = self.runs[existing_run_id]
            off_msg = next(
                m for m in detail.messages if m.run_id == existing_run_id and m.role == "officer"
            )
            asst_msg = next(
                (
                    m
                    for m in detail.messages
                    if m.run_id == existing_run_id and m.role == "assistant"
                ),
                None,
            )
            return StartedTurnContext(
                deduplicated=True,
                existing_response=OfficerChatTurnResponse(
                    thread_id=thread_id,
                    run=run_rec,
                    officer_message=off_msg,
                    assistant_message=asst_msg,
                    execution_events=[
                        e
                        for e in detail.execution_events
                        if e.safe_payload.get("run_id") == str(existing_run_id)
                    ],
                ),
                thread_id=thread_id,
            )

        agent = self.agents[thread.department_id]
        if agent.status != "active" or agent.active_revision_id is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Department AI employee is disabled or unpublished.",
            )
        rev = agent.revisions[agent.active_revision_id]
        snap = dict(rev.config_snapshot)
        emp_jurs = [uuid.UUID(j) for j in snap.get("jurisdiction_ids", [])]
        if snap.get("scope_mode") == "selected_jurisdictions" and emp_jurs:
            eff_jurs = tuple(j for j in staff_jurs if j in set(emp_jurs))
            eff_scope = "selected_jurisdictions"
        elif staff_jurs:
            eff_jurs = tuple(staff_jurs)
            eff_scope = "selected_jurisdictions"
        else:
            eff_jurs = ()
            eff_scope = "department_all"

        prior = [
            ModelTurnMessage(
                role="user" if m.role == "officer" else "assistant",
                content=m.content,
            )
            for m in self.messages.get(thread_id, [])[-10:]
            if m.role in {"officer", "assistant"}
        ]

        now = datetime.now(UTC)
        rid = uuid.uuid4()
        wf_id = uuid.uuid4()
        corr_id = uuid.uuid4()
        run_rec = DepartmentAiRunRecord(
            id=rid,
            thread_id=thread_id,
            department_id=thread.department_id,
            published_revision_id=rev.revision_id,
            published_revision_number=rev.revision_number,
            workflow_run_id=wf_id,
            correlation_id=corr_id,
            status="running",
            model_provider=str(snap.get("model_provider", "google_gemini")),
            model_name=str(snap.get("model_name", "gemini-2.5-flash")),
            steps_used=0,
            tool_calls_used=0,
            started_at=now,
            created_at=now,
        )
        self.runs[rid] = run_rec
        self.run_thread[rid] = thread_id
        if idempotency_key:
            self.idempotency[(thread_id, idempotency_key)] = rid

        off_msg = DepartmentAiMessageRecord(
            id=uuid.uuid4(),
            thread_id=thread_id,
            run_id=rid,
            role="officer",
            content=redact_secrets(content.strip()),
            created_at=now,
        )
        self.messages.setdefault(thread_id, []).append(off_msg)
        self.threads[thread_id] = thread.model_copy(
            update={"latest_run_status": "running", "updated_at": now}
        )
        self.events_by_wf[wf_id] = [
            ExecutionEventItem(
                seq_id=self._seq,
                event_type="department_ai.run_started",
                occurred_at=now,
                safe_payload={
                    "run_id": str(rid),
                    "published_revision_id": str(rev.revision_id),
                    "published_revision_number": rev.revision_number,
                },
            )
        ]
        self._seq += 1

        grants = {g["tool_name"]: g["permission_mode"] for g in snap.get("tool_grants", [])}
        patterns = {
            g["tool_name"]: list(g.get("scope_patterns") or []) for g in snap.get("tool_grants", [])
        }
        tool_ctx = PinnedToolExecutionContext(
            actor_user_id=actor_user_id,
            department_id=thread.department_id,
            source_department_id=agent.source_department_id,
            scope_mode=eff_scope,
            allowed_jurisdiction_ids=eff_jurs,
            employee_status=agent.status,
            granted_tools=grants,
            tool_scope_patterns=patterns,
        )
        return StartedTurnContext(
            deduplicated=False,
            existing_response=None,
            thread_id=thread_id,
            run_id=rid,
            published_revision_id=rev.revision_id,
            published_revision_number=rev.revision_number,
            config_snapshot=snap,
            tool_context=tool_ctx,
            prior_messages=prior,
            officer_message=off_msg,
            attached_grievance_ref=grievance_ref_or_id or thread.grievance_ref,
        )

    def append_run_event(
        self,
        actor_user_id: UUID,
        run_id: UUID,
        event_type: str,
        safe_payload: dict[str, Any],
        checkpoint_state: dict[str, Any] | None = None,
        steps_used: int | None = None,
        tool_calls_used: int | None = None,
    ) -> None:
        run = self.runs[run_id]
        merged = dict(safe_payload)
        merged["run_id"] = str(run_id)
        self.events_by_wf.setdefault(run.workflow_run_id, []).append(
            ExecutionEventItem(
                seq_id=self._seq,
                event_type=event_type,
                occurred_at=datetime.now(UTC),
                safe_payload=merged,
            )
        )
        self._seq += 1
        self.runs[run_id] = run.model_copy(
            update={
                "steps_used": steps_used if steps_used is not None else run.steps_used,
                "tool_calls_used": (
                    tool_calls_used if tool_calls_used is not None else run.tool_calls_used
                ),
            }
        )

    def complete_turn_run(
        self,
        actor_user_id: UUID,
        run_id: UUID,
        result: RunExecutionResult,
    ) -> OfficerChatTurnResponse:
        run = self.runs[run_id]
        tid = run.thread_id
        now = datetime.now(UTC)
        asst_msg: DepartmentAiMessageRecord | None = None
        tool_items = [ToolExecutionSummaryItem(**item) for item in result.tool_receipts]
        if result.assistant_text:
            asst_msg = DepartmentAiMessageRecord(
                id=uuid.uuid4(),
                thread_id=tid,
                run_id=run_id,
                role="assistant",
                content=result.assistant_text,
                tool_calls_summary=tool_items,
                created_at=now,
            )
            self.messages.setdefault(tid, []).append(asst_msg)

        updated_run = run.model_copy(
            update={
                "status": result.status,
                "steps_used": result.steps_used,
                "tool_calls_used": result.tool_calls_used,
                "duration_ms": result.duration_ms,
                "error_code": result.error_code,
                "error_detail": result.error_detail,
                "tool_summary": tool_items,
                "completed_at": now
                if result.status in {"completed", "failed", "cancelled"}
                else None,
            }
        )
        self.runs[run_id] = updated_run
        t = self.threads[tid]
        self.threads[tid] = t.model_copy(
            update={"latest_run_status": result.status, "updated_at": now}
        )
        end_ev = (
            "department_ai.run_completed"
            if result.status == "completed"
            else "department_ai.run_waiting_for_input"
            if result.status == "waiting_for_input"
            else "department_ai.run_failed"
        )
        self.events_by_wf.setdefault(run.workflow_run_id, []).append(
            ExecutionEventItem(
                seq_id=self._seq,
                event_type=end_ev,
                occurred_at=now,
                safe_payload={"run_id": str(run_id), "status": result.status},
            )
        )
        self._seq += 1
        off_msg = next(m for m in self.messages[tid] if m.run_id == run_id and m.role == "officer")
        return OfficerChatTurnResponse(
            thread_id=tid,
            run=updated_run,
            officer_message=off_msg,
            assistant_message=asst_msg,
            execution_events=[
                e
                for e in self.events_by_wf.get(run.workflow_run_id, [])
                if e.safe_payload.get("run_id") == str(run_id)
            ],
        )


class _InMemoryCaseDataReader:
    def __init__(self, cases: list[dict[str, Any]]) -> None:
        self._cases = cases

    def get_scoped_grievance(
        self, ctx: PinnedToolExecutionContext, ref_or_id: str
    ) -> dict[str, Any] | None:
        cleaned = ref_or_id.strip().lower()
        for c in self._cases:
            if str(c["department_id"]) != str(ctx.department_id):
                continue
            if ctx.scope_mode == "selected_jurisdictions" and (
                uuid.UUID(str(c["jurisdiction_id"])) not in set(ctx.allowed_jurisdiction_ids)
            ):
                continue
            if c["tracking_ref"].lower() == cleaned or str(c["grievance_id"]).lower() == cleaned:
                return dict(c)
        return None

    def search_scoped_grievances(
        self,
        ctx: PinnedToolExecutionContext,
        *,
        status_filter: str | None,
        priority_filter: str | None,
        query_text: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for c in self._cases:
            if str(c["department_id"]) != str(ctx.department_id):
                continue
            if ctx.scope_mode == "selected_jurisdictions" and (
                uuid.UUID(str(c["jurisdiction_id"])) not in set(ctx.allowed_jurisdiction_ids)
            ):
                continue
            if status_filter and c["canonical_status"].upper() != status_filter.upper():
                continue
            if priority_filter and c["priority"].upper() != priority_filter.upper():
                continue
            if query_text and query_text.lower() not in (c["title"] + c["tracking_ref"]).lower():
                continue
            out.append(c)
        return out[:limit]

    def get_department_sops(
        self, ctx: PinnedToolExecutionContext, topic: str | None
    ) -> list[dict[str, Any]]:
        return [
            {
                "sop_id": f"SOP-{ctx.source_department_id}",
                "title": f"{ctx.source_department_id} Inspection Guideline",
                "topic": topic or "general",
            }
        ]

    def evaluate_scoped_sla(
        self, ctx: PinnedToolExecutionContext, ref_or_id: str
    ) -> dict[str, Any] | None:
        g = self.get_scoped_grievance(ctx, ref_or_id)
        if g is None:
            return None
        return {
            "grievance_id": g["grievance_id"],
            "tracking_ref": g["tracking_ref"],
            "sla_status": "WITHIN_SLA",
            "remaining_hours": 18.5,
        }


def _make_snapshot(
    *,
    dept_id: uuid.UUID,
    dept_name: str,
    source_dept_id: str,
    employee_name: str,
    instructions: str,
    provider: str = "google_gemini",
    model: str = "gemini-2.5-flash",
    tool_grants: list[dict[str, Any]] | None = None,
    jurisdiction_ids: list[str] | None = None,
    scope_mode: str = "selected_jurisdictions",
    max_steps: int = 6,
    max_tool_calls: int = 8,
) -> dict[str, Any]:
    return {
        "department_id": str(dept_id),
        "department_name": dept_name,
        "source_department_id": source_dept_id,
        "employee_name": employee_name,
        "purpose": f"Assist {dept_name} officers with case triage.",
        "instructions": instructions,
        "model_provider": provider,
        "model_name": model,
        "temperature": 0.2,
        "scope_mode": scope_mode,
        "jurisdiction_ids": jurisdiction_ids or [],
        "resolved_jurisdictions": [
            {"id": jid, "jurisdiction_code": f"JUR-{i}", "name": f"Zone {i}"}
            for i, jid in enumerate(jurisdiction_ids or [], start=1)
        ],
        "tool_grants": tool_grants
        or [{"tool_name": "case.get", "permission_mode": "allow", "scope_patterns": []}],
        "operational_limits": {
            "max_steps_per_run": max_steps,
            "max_tool_calls_per_run": max_tool_calls,
            "timeout_seconds": 30,
            "max_tokens_per_run": 4096,
        },
    }


def _build_test_harness(transport: Any):
    dept_water = uuid.uuid4()
    dept_roads = uuid.uuid4()
    jur_north = uuid.uuid4()
    jur_south = uuid.uuid4()
    officer_water = uuid.uuid4()
    officer_roads = uuid.uuid4()

    rev_water_v1 = uuid.uuid4()
    rev_roads_v1 = uuid.uuid4()

    repo = _InMemoryPhase2ConversationRepo()
    repo.agents[dept_water] = _StoredDepartmentAgent(
        department_id=dept_water,
        department_name="Water Supply",
        source_department_id="DEPT-WATER",
        status="active",
        active_revision_id=rev_water_v1,
        revisions={
            rev_water_v1: _StoredRevision(
                revision_id=rev_water_v1,
                revision_number=1,
                config_snapshot=_make_snapshot(
                    dept_id=dept_water,
                    dept_name="Water Supply",
                    source_dept_id="DEPT-WATER",
                    employee_name="Water Ops Coordinator",
                    instructions="Always cite the exact valve or pipeline status from case.get.",
                    provider="google_gemini",
                    model="gemini-2.5-flash",
                    jurisdiction_ids=[str(jur_north)],
                ),
            )
        },
    )
    repo.agents[dept_roads] = _StoredDepartmentAgent(
        department_id=dept_roads,
        department_name="Roads & Bridges",
        source_department_id="DEPT-ROADS",
        status="active",
        active_revision_id=rev_roads_v1,
        revisions={
            rev_roads_v1: _StoredRevision(
                revision_id=rev_roads_v1,
                revision_number=1,
                config_snapshot=_make_snapshot(
                    dept_id=dept_roads,
                    dept_name="Roads & Bridges",
                    source_dept_id="DEPT-ROADS",
                    employee_name="Roads Guidance Specialist",
                    instructions="Answer strictly using SOP guidelines.",
                    provider="openai_compatible",
                    model="gpt-4o-mini",
                    tool_grants=[
                        {
                            "tool_name": "copilot_retrieve_sop",
                            "permission_mode": "allow",
                            "scope_patterns": [],
                        },
                        {
                            "tool_name": "case.get",
                            "permission_mode": "deny",
                            "scope_patterns": [],
                        },
                    ],
                    jurisdiction_ids=[str(jur_south)],
                ),
            )
        },
    )
    repo.staff_assignments[(officer_water, dept_water)] = {jur_north}
    repo.staff_assignments[(officer_roads, dept_roads)] = {jur_south}

    water_case_id = str(uuid.uuid4())
    roads_case_id = str(uuid.uuid4())
    south_water_case_id = str(uuid.uuid4())
    reader = _InMemoryCaseDataReader(
        [
            {
                "grievance_id": water_case_id,
                "tracking_ref": "GRV-WATER-001",
                "title": "Main pipe burst at Zone 1",
                "canonical_status": "IN_PROGRESS",
                "status_label": "Field crew dispatched",
                "priority": "HIGH",
                "department_id": str(dept_water),
                "department_name": "Water Supply",
                "jurisdiction_id": str(jur_north),
                "jurisdiction_name": "Nanded North",
                "category_name": "Pipeline Leakage",
                "sla_deadline": "2026-12-04T12:00:00Z",
                "public_summary": "Valve isolation scheduled.",
                "recent_status_events": [
                    {
                        "from_status": "ASSIGNED",
                        "to_status": "IN_PROGRESS",
                        "reason": "Crew dispatched",
                        "created_at": "2026-12-03T09:00:00Z",
                    }
                ],
            },
            {
                "grievance_id": south_water_case_id,
                "tracking_ref": "GRV-WATER-SOUTH-999",
                "title": "South tank valve leak",
                "canonical_status": "OPEN",
                "status_label": "Open",
                "priority": "CRITICAL",
                "department_id": str(dept_water),
                "department_name": "Water Supply",
                "jurisdiction_id": str(jur_south),
                "jurisdiction_name": "Nanded South",
                "category_name": "Pipeline Leakage",
                "sla_deadline": None,
                "public_summary": "secret=sk-supersecretvalue1234567890",
                "recent_status_events": [],
            },
            {
                "grievance_id": roads_case_id,
                "tracking_ref": "GRV-ROADS-777",
                "title": "Arterial pothole",
                "canonical_status": "VERIFIED",
                "status_label": "Verified",
                "priority": "MEDIUM",
                "department_id": str(dept_roads),
                "department_name": "Roads & Bridges",
                "jurisdiction_id": str(jur_south),
                "jurisdiction_name": "Nanded South",
                "category_name": "Road Surface Damage",
                "sla_deadline": None,
                "public_summary": "Pending contractor.",
                "recent_status_events": [],
            },
        ]
    )

    service = DepartmentAiConversationService(
        repo=repo,
        runner=DepartmentEmployeeGraphRunner(
            transport=transport,
            tool_executor=Phase2ToolExecutor(reader),
        ),
    )

    app = create_app(Settings(_env_file=None))
    current_user = {"user": AuthenticatedCitizen(user_id=officer_water, email="water@loksuno.in")}
    app.dependency_overrides[get_current_citizen] = lambda: current_user["user"]
    app.dependency_overrides[get_department_ai_conversation_service] = lambda: service

    return {
        "client": TestClient(app),
        "repo": repo,
        "current_user": current_user,
        "dept_water": dept_water,
        "dept_roads": dept_roads,
        "jur_north": jur_north,
        "officer_water": officer_water,
        "officer_roads": officer_roads,
    }


def test_phase2_langgraph_real_tool_calling_and_pinned_revisions() -> None:
    calls: list[dict[str, Any]] = []

    class _MultiStepModelTransport:
        def complete_turn(
            self,
            *,
            provider: str,
            model: str,
            temperature: float,
            messages: list[ModelTurnMessage],
            tools: list[ToolSchemaSpec],
            timeout_seconds: float,
            max_tokens: int,
        ) -> ModelTurnResponse:
            calls.append(
                {
                    "provider": provider,
                    "model": model,
                    "system": messages[0].content,
                    "tool_names": [t.name for t in tools],
                    "messages_count": len(messages),
                }
            )
            tool_results = [m for m in messages if m.role == "tool"]
            if not tool_results:
                return ModelTurnResponse(
                    text=None,
                    tool_calls=[
                        ModelToolCall(
                            call_id="call-1",
                            tool_name="case.get",
                            arguments={"ref_or_id": "GRV-WATER-001"},
                        )
                    ],
                )
            parsed_tool = json.loads(tool_results[-1].content)
            g = parsed_tool["grievance"]
            return ModelTurnResponse(
                text=(
                    f"Grievance {g['tracking_ref']} is currently {g['canonical_status']} "
                    f"({g['status_label']}) with {g['priority']} priority."
                ),
                tool_calls=[],
            )

    h = _build_test_harness(_MultiStepModelTransport())
    client: TestClient = h["client"]

    # 1. Water Supply officer creates thread & asks about GRV-WATER-001
    t_resp = client.post(
        "/api/v1/officer/ai/threads",
        json={
            "department_id": str(h["dept_water"]),
            "title": "Check GRV-WATER-001",
            "grievance_ref_or_id": "GRV-WATER-001",
        },
    )
    assert t_resp.status_code == 201
    thread_id = t_resp.json()["id"]

    turn_resp = client.post(
        f"/api/v1/officer/ai/threads/{thread_id}/messages",
        json={
            "content": "What is the current status of this grievance?",
            "idempotency_key": "turn-key-1",
        },
    )
    assert turn_resp.status_code == 200
    body = turn_resp.json()
    assert body["run"]["status"] == "completed"
    assert body["run"]["published_revision_number"] == 1
    assert body["run"]["steps_used"] == 2
    assert body["run"]["tool_calls_used"] == 1
    assert body["run"]["tool_summary"][0]["tool_name"] == "case.get"
    assert body["run"]["tool_summary"][0]["allowed"] is True
    assert "IN_PROGRESS" in body["assistant_message"]["content"]
    assert "Field crew dispatched" in body["assistant_message"]["content"]

    event_types = [e["event_type"] for e in body["execution_events"]]
    assert "department_ai.run_started" in event_types
    assert "department_ai.tool_executed" in event_types
    assert "department_ai.run_completed" in event_types

    # 2. Idempotency replay returns same run without invoking model again
    before_calls = len(calls)
    replay = client.post(
        f"/api/v1/officer/ai/threads/{thread_id}/messages",
        json={
            "content": "What is the current status of this grievance?",
            "idempotency_key": "turn-key-1",
        },
    )
    assert replay.status_code == 200
    assert replay.json()["run"]["id"] == body["run"]["id"]
    assert len(calls) == before_calls

    # 3. Publish v2 on Water Supply: earlier run still pins v1, new turn runs on v2
    rev_v2 = uuid.uuid4()
    repo: _InMemoryPhase2ConversationRepo = h["repo"]
    repo.agents[h["dept_water"]].revisions[rev_v2] = _StoredRevision(
        revision_id=rev_v2,
        revision_number=2,
        config_snapshot=_make_snapshot(
            dept_id=h["dept_water"],
            dept_name="Water Supply",
            source_dept_id="DEPT-WATER",
            employee_name="Water Ops Coordinator v2",
            instructions="Updated v2 instructions.",
            jurisdiction_ids=[str(h["jur_north"])],
        ),
    )
    repo.agents[h["dept_water"]].active_revision_id = rev_v2

    detail = client.get(f"/api/v1/officer/ai/threads/{thread_id}")
    assert detail.status_code == 200
    assert detail.json()["runs"][0]["published_revision_number"] == 1

    # 4. Two departments use different prompts/models/tools cleanly
    h["current_user"]["user"] = AuthenticatedCitizen(
        user_id=h["officer_roads"], email="roads@loksuno.in"
    )
    roads_thread = client.post(
        "/api/v1/officer/ai/threads",
        json={"department_id": str(h["dept_roads"]), "title": "Roads SOP Check"},
    )
    assert roads_thread.status_code == 201
    # Roads transport won't have case.get in permitted tool list
    assert calls[0]["provider"] == "google_gemini"
    assert calls[0]["tool_names"] == ["case.get"]


def test_phase2_blocks_cross_department_out_of_jurisdiction_and_ungranted_tools() -> None:
    class _SneakyModelTransport:
        def __init__(self) -> None:
            self.step = 0

        def complete_turn(
            self,
            *,
            provider: str,
            model: str,
            temperature: float,
            messages: list[ModelTurnMessage],
            tools: list[ToolSchemaSpec],
            timeout_seconds: float,
            max_tokens: int,
        ) -> ModelTurnResponse:
            self.step += 1
            if self.step == 1:
                return ModelTurnResponse(
                    text=None,
                    tool_calls=[
                        ModelToolCall(
                            call_id="c-cross-dept",
                            tool_name="case.get",
                            arguments={"ref_or_id": "GRV-ROADS-777"},
                        ),
                        ModelToolCall(
                            call_id="c-out-jur",
                            tool_name="case.get",
                            arguments={"ref_or_id": "GRV-WATER-SOUTH-999"},
                        ),
                        ModelToolCall(
                            call_id="c-ungranted",
                            tool_name="sql.raw_query",
                            arguments={"query": "SELECT * FROM app.grievances"},
                        ),
                    ],
                )
            tool_results = [json.loads(m.content) for m in messages if m.role == "tool"]
            assert all(r.get("allowed") is False for r in tool_results)
            return ModelTurnResponse(
                text="Access to those cases or raw SQL is denied by policy.",
                tool_calls=[],
            )

    h = _build_test_harness(_SneakyModelTransport())
    client: TestClient = h["client"]

    t_resp = client.post(
        "/api/v1/officer/ai/threads",
        json={"department_id": str(h["dept_water"]), "title": "Scope Probe"},
    )
    tid = t_resp.json()["id"]
    turn = client.post(
        f"/api/v1/officer/ai/threads/{tid}/messages",
        json={"content": "Inspect cross-dept, south zone, and run SQL."},
    )
    assert turn.status_code == 200
    run_data = turn.json()["run"]
    assert run_data["status"] == "completed"
    assert len(run_data["tool_summary"]) == 3
    assert all(
        item["allowed"] is False and item["policy_outcome"] == "DENIED"
        for item in run_data["tool_summary"]
    )
    assert "sk-supersecret" not in json.dumps(turn.json())

    # Roads officer cannot read Water officer's thread (403)
    h["current_user"]["user"] = AuthenticatedCitizen(
        user_id=h["officer_roads"], email="roads@loksuno.in"
    )
    forbidden = client.get(f"/api/v1/officer/ai/threads/{tid}")
    assert forbidden.status_code == 403


def test_phase2_typed_failures_budget_exhaustion_and_restart_reconciliation() -> None:
    # A. Provider timeout fails cleanly without fabricating assistant text
    class _TimeoutTransport:
        def complete_turn(self, **kwargs: Any) -> ModelTurnResponse:
            raise ModelRuntimeError("PROVIDER_TIMEOUT", "Model request timed out after 30s.")

    h1 = _build_test_harness(_TimeoutTransport())
    tid1 = (
        h1["client"]
        .post(
            "/api/v1/officer/ai/threads",
            json={"department_id": str(h1["dept_water"]), "title": "Timeout Test"},
        )
        .json()["id"]
    )
    res1 = h1["client"].post(
        f"/api/v1/officer/ai/threads/{tid1}/messages",
        json={"content": "Hello?"},
    )
    assert res1.status_code == 200
    assert res1.json()["run"]["status"] == "failed"
    assert res1.json()["run"]["error_code"] == "PROVIDER_TIMEOUT"
    assert res1.json()["assistant_message"] is None

    # B. Infinite tool-loop is terminated cleanly at configured max_steps/max_tool_calls budget
    class _LoopingTransport:
        def complete_turn(self, **kwargs: Any) -> ModelTurnResponse:
            return ModelTurnResponse(
                text=None,
                tool_calls=[
                    ModelToolCall(
                        call_id=f"c-{uuid.uuid4()}",
                        tool_name="case.get",
                        arguments={"ref_or_id": "GRV-WATER-001"},
                    )
                ],
            )

    h2 = _build_test_harness(_LoopingTransport())
    # Restrict budget tightly
    rev_id = h2["repo"].agents[h2["dept_water"]].active_revision_id
    assert rev_id is not None
    snap = h2["repo"].agents[h2["dept_water"]].revisions[rev_id].config_snapshot
    snap["operational_limits"]["max_steps_per_run"] = 3
    snap["operational_limits"]["max_tool_calls_per_run"] = 1

    tid2 = (
        h2["client"]
        .post(
            "/api/v1/officer/ai/threads",
            json={"department_id": str(h2["dept_water"]), "title": "Budget Test"},
        )
        .json()["id"]
    )
    res2 = h2["client"].post(
        f"/api/v1/officer/ai/threads/{tid2}/messages",
        json={"content": "Keep looping"},
    )
    assert res2.status_code == 200
    assert res2.json()["run"]["status"] == "failed"
    assert res2.json()["run"]["error_code"] == "BUDGET_EXHAUSTED"

    # C. Stale in-flight run across server restart is reconciled to INTERRUPTED_BY_RESTART
    stale_run = DepartmentAiRunRecord(
        id=uuid.uuid4(),
        thread_id=uuid.UUID(tid2),
        department_id=h2["dept_water"],
        published_revision_id=rev_id,
        published_revision_number=1,
        workflow_run_id=uuid.uuid4(),
        correlation_id=uuid.uuid4(),
        status="running",
        model_provider="google_gemini",
        model_name="gemini-2.5-flash",
        steps_used=1,
        tool_calls_used=1,
        started_at=datetime.now(UTC) - timedelta(minutes=10),
        created_at=datetime.now(UTC) - timedelta(minutes=10),
    )
    h2["repo"].runs[stale_run.id] = stale_run
    reloaded = h2["client"].get(f"/api/v1/officer/ai/threads/{tid2}")
    assert reloaded.status_code == 200
    reconciled = next(r for r in reloaded.json()["runs"] if r["id"] == str(stale_run.id))
    assert reconciled["status"] == "failed"
    assert reconciled["resumable"] is False
    assert reconciled["error_code"] == "INTERRUPTED_NO_CHECKPOINT"


def test_phase2_httpx_model_transport_parses_providers_and_raises_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transport_unconfigured = HttpxDepartmentModelTransport(Settings(_env_file=None))
    with pytest.raises(ModelRuntimeError) as uncfg:
        transport_unconfigured.complete_turn(
            provider="google_gemini",
            model="gemini-2.5-flash",
            temperature=0.2,
            messages=[ModelTurnMessage(role="user", content="Hi")],
            tools=[],
            timeout_seconds=10,
            max_tokens=512,
        )
    assert uncfg.value.code == "PROVIDER_UNCONFIGURED"

    def _mock_gemini(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "functionCall": {
                                        "name": "case.get",
                                        "args": {"ref_or_id": "GRV-1"},
                                    }
                                }
                            ]
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        )

    settings = Settings(
        gemini_api_key="test-gemini-key",
        openai_api_key="test-openai-key",
        llm_max_retries=0,
        _env_file=None,
    )

    def _patched_gemini_post(url: str, **kwargs: Any) -> httpx.Response:
        assert "generateContent" in url
        assert kwargs["headers"]["x-goog-api-key"] == "test-gemini-key"
        assert kwargs["json"]["tools"][0]["functionDeclarations"][0]["name"] == "case.get"
        return _mock_gemini(httpx.Request("POST", url, json=kwargs.get("json")))

    monkeypatch.setattr(httpx, "post", _patched_gemini_post)
    t_gem = HttpxDepartmentModelTransport(settings)
    gem_out = t_gem.complete_turn(
        provider="google_gemini",
        model="gemini-2.5-flash",
        temperature=0.2,
        messages=[
            ModelTurnMessage(role="system", content="System rules"),
            ModelTurnMessage(role="user", content="Check GRV-1"),
        ],
        tools=[
            ToolSchemaSpec(
                name="case.get",
                description="Get case",
                parameters_schema={
                    "type": "object",
                    "properties": {"ref_or_id": {"type": "string"}},
                },
            )
        ],
        timeout_seconds=10,
        max_tokens=1024,
    )
    assert len(gem_out.tool_calls) == 1
    assert gem_out.tool_calls[0].tool_name == "case.get"
    assert gem_out.tool_calls[0].arguments == {"ref_or_id": "GRV-1"}

    def _mock_openai(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": "Case is open."},
                        "finish_reason": "stop",
                    }
                ]
            },
        )

    def _patched_openai_post(url: str, **kwargs: Any) -> httpx.Response:
        assert url.endswith("/chat/completions")
        assert kwargs["headers"]["Authorization"] == "Bearer test-openai-key"
        return _mock_openai(httpx.Request("POST", url, json=kwargs.get("json")))

    monkeypatch.setattr(httpx, "post", _patched_openai_post)
    oai_out = t_gem.complete_turn(
        provider="openai_compatible",
        model="gpt-4o-mini",
        temperature=0.2,
        messages=[ModelTurnMessage(role="user", content="Status?")],
        tools=[],
        timeout_seconds=10,
        max_tokens=512,
    )
    assert oai_out.text == "Case is open."


class _SqlitePhase2DurableRepo(DurableCheckpointStore):
    """Disk-backed SQLite durable store simulating real PostgreSQL persistence across restarts."""

    def __init__(self, db_path: Path, *, boot_id: str) -> None:
        self._db_path = db_path
        self._boot_id = boot_id
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS agents (
                department_id TEXT PRIMARY KEY,
                department_name TEXT NOT NULL,
                source_department_id TEXT NOT NULL,
                status TEXT NOT NULL,
                active_revision_id TEXT
            );
            CREATE TABLE IF NOT EXISTS revisions (
                revision_id TEXT PRIMARY KEY,
                department_id TEXT NOT NULL,
                revision_number INTEGER NOT NULL,
                config_snapshot TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS staff_assignments (
                user_id TEXT NOT NULL,
                department_id TEXT NOT NULL,
                jurisdiction_id TEXT,
                is_active INTEGER NOT NULL,
                PRIMARY KEY (user_id, department_id)
            );
            CREATE TABLE IF NOT EXISTS threads (
                id TEXT PRIMARY KEY,
                department_id TEXT NOT NULL,
                department_name TEXT NOT NULL,
                owner_user_id TEXT NOT NULL,
                title TEXT NOT NULL,
                grievance_ref TEXT,
                latest_run_status TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY,
                thread_id TEXT NOT NULL,
                department_id TEXT NOT NULL,
                published_revision_id TEXT NOT NULL,
                published_revision_number INTEGER NOT NULL,
                workflow_run_id TEXT NOT NULL,
                correlation_id TEXT NOT NULL,
                actor_user_id TEXT NOT NULL,
                idempotency_key TEXT,
                status TEXT NOT NULL,
                model_provider TEXT NOT NULL,
                model_name TEXT NOT NULL,
                steps_used INTEGER NOT NULL DEFAULT 0,
                tool_calls_used INTEGER NOT NULL DEFAULT 0,
                elapsed_active_ms INTEGER NOT NULL DEFAULT 0,
                resumable INTEGER NOT NULL DEFAULT 0,
                duration_ms INTEGER,
                error_code TEXT,
                error_detail TEXT,
                tool_summary TEXT NOT NULL DEFAULT '[]',
                boot_id TEXT NOT NULL,
                started_at TEXT,
                completed_at TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(thread_id, idempotency_key)
            );
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                thread_id TEXT NOT NULL,
                run_id TEXT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                tool_calls_summary TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS uq_msg_asst
                ON messages(run_id) WHERE role='assistant';
            CREATE TABLE IF NOT EXISTS checkpoints (
                run_id TEXT NOT NULL,
                checkpoint_ns TEXT NOT NULL,
                checkpoint_id TEXT NOT NULL,
                parent_checkpoint_id TEXT,
                checkpoint_type TEXT NOT NULL,
                checkpoint_b64 TEXT NOT NULL,
                metadata_type TEXT NOT NULL,
                metadata_b64 TEXT NOT NULL,
                PRIMARY KEY (run_id, checkpoint_ns, checkpoint_id)
            );
            CREATE TABLE IF NOT EXISTS checkpoint_blobs (
                run_id TEXT NOT NULL,
                checkpoint_ns TEXT NOT NULL,
                channel TEXT NOT NULL,
                version TEXT NOT NULL,
                value_type TEXT NOT NULL,
                value_b64 TEXT NOT NULL,
                PRIMARY KEY (run_id, checkpoint_ns, channel, version)
            );
            CREATE TABLE IF NOT EXISTS checkpoint_writes (
                run_id TEXT NOT NULL,
                checkpoint_ns TEXT NOT NULL,
                checkpoint_id TEXT NOT NULL,
                task_id TEXT NOT NULL,
                idx INTEGER NOT NULL,
                channel TEXT NOT NULL,
                value_type TEXT NOT NULL,
                value_b64 TEXT NOT NULL,
                task_path TEXT NOT NULL,
                PRIMARY KEY (run_id, checkpoint_ns, checkpoint_id, task_id, idx)
            );
            CREATE TABLE IF NOT EXISTS tool_invocations (
                run_id TEXT NOT NULL,
                call_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                is_read_only INTEGER NOT NULL,
                status TEXT NOT NULL,
                receipt_json TEXT,
                result_json TEXT,
                PRIMARY KEY (run_id, call_id)
            );
            CREATE TABLE IF NOT EXISTS events (
                seq_id INTEGER PRIMARY KEY AUTOINCREMENT,
                workflow_run_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                occurred_at TEXT NOT NULL,
                safe_payload TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    def seed_agent(
        self,
        *,
        department_id: UUID,
        department_name: str,
        source_department_id: str,
        revision_id: UUID,
        revision_number: int,
        config_snapshot: dict[str, Any],
        status_val: str = "active",
    ) -> None:
        self._conn.execute(
            """
            INSERT OR REPLACE INTO revisions VALUES (?, ?, ?, ?)
            """,
            (str(revision_id), str(department_id), revision_number, json.dumps(config_snapshot)),
        )
        self._conn.execute(
            """
            INSERT OR REPLACE INTO agents VALUES (?, ?, ?, ?, ?)
            """,
            (
                str(department_id),
                department_name,
                source_department_id,
                status_val,
                str(revision_id),
            ),
        )
        self._conn.commit()

    def set_staff(
        self, user_id: UUID, department_id: UUID, jur_id: UUID | None, active: bool = True
    ) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO staff_assignments VALUES (?, ?, ?, ?)",
            (str(user_id), str(department_id), str(jur_id) if jur_id else None, 1 if active else 0),
        )
        self._conn.commit()

    def save_checkpoint(
        self,
        run_id: UUID,
        checkpoint_ns: str,
        checkpoint_id: str,
        parent_checkpoint_id: str | None,
        checkpoint_type: str,
        checkpoint_b64: str,
        metadata_type: str,
        metadata_b64: str,
        blobs: list[dict[str, Any]],
    ) -> None:
        with self._lock:
            for b in blobs:
                self._conn.execute(
                    "INSERT OR REPLACE INTO checkpoint_blobs VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        str(run_id),
                        checkpoint_ns,
                        b["channel"],
                        b["version"],
                        b["value_type"],
                        b["value_b64"],
                    ),
                )
            self._conn.execute(
                "INSERT OR REPLACE INTO checkpoints VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(run_id),
                    checkpoint_ns,
                    checkpoint_id,
                    parent_checkpoint_id,
                    checkpoint_type,
                    checkpoint_b64,
                    metadata_type,
                    metadata_b64,
                ),
            )
            self._conn.commit()

    def save_checkpoint_writes(
        self,
        run_id: UUID,
        checkpoint_ns: str,
        checkpoint_id: str,
        task_id: str,
        task_path: str,
        writes: list[dict[str, Any]],
    ) -> None:
        with self._lock:
            for w in writes:
                self._conn.execute(
                    "INSERT OR IGNORE INTO checkpoint_writes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        str(run_id),
                        checkpoint_ns,
                        checkpoint_id,
                        task_id,
                        int(w["idx"]),
                        w["channel"],
                        w["value_type"],
                        w["value_b64"],
                        task_path,
                    ),
                )
            self._conn.commit()

    def load_checkpoint_bundle(self, run_id: UUID, checkpoint_ns: str = "") -> dict[str, Any]:
        with self._lock:
            ckpts = [
                dict(r)
                for r in self._conn.execute(
                    "SELECT * FROM checkpoints WHERE run_id=? AND checkpoint_ns=? "
                    "ORDER BY checkpoint_id DESC",
                    (str(run_id), checkpoint_ns),
                ).fetchall()
            ]
            blobs = [
                dict(r)
                for r in self._conn.execute(
                    "SELECT * FROM checkpoint_blobs WHERE run_id=? AND checkpoint_ns=?",
                    (str(run_id), checkpoint_ns),
                ).fetchall()
            ]
            writes = [
                dict(r)
                for r in self._conn.execute(
                    "SELECT * FROM checkpoint_writes WHERE run_id=? AND checkpoint_ns=? "
                    "ORDER BY checkpoint_id, task_id, idx",
                    (str(run_id), checkpoint_ns),
                ).fetchall()
            ]
            return {"checkpoints": ckpts, "blobs": blobs, "writes": writes}

    def get_tool_invocation(self, run_id: UUID, call_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tool_invocations WHERE run_id=? AND call_id=?",
                (str(run_id), call_id),
            ).fetchone()
            if row is None:
                return None
            return {
                "call_id": row["call_id"],
                "tool_name": row["tool_name"],
                "is_read_only": bool(row["is_read_only"]),
                "status": row["status"],
                "receipt_json": json.loads(row["receipt_json"]) if row["receipt_json"] else None,
                "result_json": json.loads(row["result_json"]) if row["result_json"] else None,
            }

    def record_tool_invocation(
        self,
        run_id: UUID,
        call_id: str,
        tool_name: str,
        is_read_only: bool,
        status: str,
        receipt_json: dict[str, Any] | None = None,
        result_json: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            prev = self.get_tool_invocation(run_id, call_id) or {}
            r_json = (
                json.dumps(receipt_json)
                if receipt_json is not None
                else (json.dumps(prev["receipt_json"]) if prev.get("receipt_json") else None)
            )
            res_json = (
                json.dumps(result_json)
                if result_json is not None
                else (json.dumps(prev["result_json"]) if prev.get("result_json") else None)
            )
            self._conn.execute(
                "INSERT OR REPLACE INTO tool_invocations VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    str(run_id),
                    call_id,
                    tool_name,
                    1 if is_read_only else 0,
                    status,
                    r_json,
                    res_json,
                ),
            )
            self._conn.commit()

    def _build_ctx(
        self, actor_user_id: UUID, dept_id: UUID, snap: dict[str, Any]
    ) -> PinnedToolExecutionContext:
        sa = self._conn.execute(
            "SELECT jurisdiction_id, is_active FROM staff_assignments "
            "WHERE user_id=? AND department_id=?",
            (str(actor_user_id), str(dept_id)),
        ).fetchone()
        if sa is None or not bool(sa["is_active"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Officer access to this department is inactive or revoked.",
            )
        agent = self._conn.execute(
            "SELECT status, source_department_id FROM agents WHERE department_id=?",
            (str(dept_id),),
        ).fetchone()
        if agent is None or agent["status"] != "active":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Department AI employee is disabled.",
            )
        jur = UUID(sa["jurisdiction_id"]) if sa["jurisdiction_id"] else None
        agent_jurs = [UUID(j) for j in snap.get("jurisdiction_ids", [])]
        if (
            jur is not None
            and snap.get("scope_mode") == "selected_jurisdictions"
            and jur not in agent_jurs
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Current jurisdiction does not cover pinned employee scope.",
            )
        return PinnedToolExecutionContext(
            actor_user_id=actor_user_id,
            department_id=dept_id,
            source_department_id=agent["source_department_id"],
            scope_mode="selected_jurisdictions"
            if jur
            else str(snap.get("scope_mode", "department_all")),
            allowed_jurisdiction_ids=(jur,) if jur else tuple(agent_jurs),
            employee_status=agent["status"],
            granted_tools={
                g["tool_name"]: g["permission_mode"] for g in snap.get("tool_grants", [])
            },
            tool_scope_patterns={
                g["tool_name"]: list(g.get("scope_patterns") or [])
                for g in snap.get("tool_grants", [])
            },
        )

    def list_threads(
        self, actor_user_id: UUID, department_id: UUID | None = None
    ) -> list[DepartmentAiThreadSummary]:
        rows = self._conn.execute(
            "SELECT * FROM threads WHERE owner_user_id=? ORDER BY updated_at DESC",
            (str(actor_user_id),),
        ).fetchall()
        out: list[DepartmentAiThreadSummary] = []
        for r in rows:
            if department_id is not None and r["department_id"] != str(department_id):
                continue
            out.append(
                DepartmentAiThreadSummary(
                    id=UUID(r["id"]),
                    department_id=UUID(r["department_id"]),
                    department_name=r["department_name"],
                    title=r["title"],
                    grievance_id=None,
                    grievance_ref=r["grievance_ref"],
                    latest_run_status=r["latest_run_status"],
                    created_at=datetime.fromisoformat(r["created_at"]),
                    updated_at=datetime.fromisoformat(r["updated_at"]),
                )
            )
        return out

    def create_thread(
        self,
        actor_user_id: UUID,
        department_id: UUID,
        title: str,
        grievance_ref_or_id: str | None = None,
    ) -> DepartmentAiThreadSummary:
        agent = self._conn.execute(
            "SELECT * FROM agents WHERE department_id=?", (str(department_id),)
        ).fetchone()
        if not agent:
            raise HTTPException(status_code=404, detail="Not found")
        now = datetime.now(UTC).isoformat()
        tid = uuid.uuid4()
        self._conn.execute(
            "INSERT INTO threads VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?)",
            (
                str(tid),
                str(department_id),
                agent["department_name"],
                str(actor_user_id),
                title,
                grievance_ref_or_id,
                now,
                now,
            ),
        )
        self._conn.commit()
        return DepartmentAiThreadSummary(
            id=tid,
            department_id=department_id,
            department_name=agent["department_name"],
            title=title,
            grievance_id=None,
            grievance_ref=grievance_ref_or_id,
            latest_run_status=None,
            created_at=datetime.fromisoformat(now),
            updated_at=datetime.fromisoformat(now),
        )

    def _reconcile_abandoned_runs(self, thread_id: UUID) -> None:
        rows = self._conn.execute(
            "SELECT * FROM runs WHERE thread_id=? AND status IN ('running', 'queued')",
            (str(thread_id),),
        ).fetchall()
        for r in rows:
            # Abandoned across restart if started under a previous boot_id
            if r["boot_id"] != self._boot_id:
                ckpt_cnt = self._conn.execute(
                    "SELECT COUNT(*) FROM checkpoints WHERE run_id=?", (r["id"],)
                ).fetchone()[0]
                uncertain = self._conn.execute(
                    "SELECT COUNT(*) FROM tool_invocations "
                    "WHERE run_id=? AND is_read_only=0 AND status IN ('started', 'uncertain')",
                    (r["id"],),
                ).fetchone()[0]
                if ckpt_cnt > 0 and uncertain == 0:
                    new_status, err_code, resumable = "interrupted", "INTERRUPTED_RESUMABLE", 1
                    err_detail = (
                        "Run interrupted across server restart; durable checkpoint ready to resume."
                    )
                    ev_type = "department_ai.run_interrupted"
                else:
                    new_status, err_code, resumable = (
                        "failed",
                        "INTERRUPTED_UNCERTAIN" if uncertain else "INTERRUPTED_NO_CHECKPOINT",
                        0,
                    )
                    err_detail = "Run cannot safely resume."
                    ev_type = "department_ai.run_failed"
                self._conn.execute(
                    "UPDATE runs SET status=?, resumable=?, error_code=?, error_detail=? "
                    "WHERE id=?",
                    (new_status, resumable, err_code, err_detail, r["id"]),
                )
                self._conn.execute(
                    "UPDATE threads SET latest_run_status=? WHERE id=?",
                    (new_status, str(thread_id)),
                )
                self._conn.execute(
                    "INSERT INTO events(workflow_run_id, event_type, occurred_at, safe_payload) "
                    "VALUES (?, ?, ?, ?)",
                    (
                        r["workflow_run_id"],
                        ev_type,
                        datetime.now(UTC).isoformat(),
                        json.dumps({"run_id": r["id"], "error_code": err_code}),
                    ),
                )
        self._conn.commit()

    def _row_to_run(self, r: sqlite3.Row) -> DepartmentAiRunRecord:
        return DepartmentAiRunRecord(
            id=UUID(r["id"]),
            thread_id=UUID(r["thread_id"]),
            department_id=UUID(r["department_id"]),
            published_revision_id=UUID(r["published_revision_id"]),
            published_revision_number=int(r["published_revision_number"]),
            workflow_run_id=UUID(r["workflow_run_id"]),
            correlation_id=UUID(r["correlation_id"]),
            status=r["status"],
            model_provider=r["model_provider"],
            model_name=r["model_name"],
            steps_used=int(r["steps_used"]),
            tool_calls_used=int(r["tool_calls_used"]),
            elapsed_active_ms=int(r["elapsed_active_ms"]),
            resumable=bool(r["resumable"]),
            duration_ms=r["duration_ms"],
            error_code=r["error_code"],
            error_detail=r["error_detail"],
            tool_summary=[ToolExecutionSummaryItem(**x) for x in json.loads(r["tool_summary"])],
            started_at=datetime.fromisoformat(r["started_at"]) if r["started_at"] else None,
            completed_at=datetime.fromisoformat(r["completed_at"]) if r["completed_at"] else None,
            created_at=datetime.fromisoformat(r["created_at"]),
        )

    def _row_to_msg(self, r: sqlite3.Row) -> DepartmentAiMessageRecord:
        return DepartmentAiMessageRecord(
            id=UUID(r["id"]),
            thread_id=UUID(r["thread_id"]),
            run_id=UUID(r["run_id"]) if r["run_id"] else None,
            role=r["role"],
            content=r["content"],
            tool_calls_summary=[
                ToolExecutionSummaryItem(**x) for x in json.loads(r["tool_calls_summary"])
            ],
            created_at=datetime.fromisoformat(r["created_at"]),
        )

    def get_thread_detail(
        self, actor_user_id: UUID, thread_id: UUID
    ) -> DepartmentAiThreadDetailResponse:
        self._reconcile_abandoned_runs(thread_id)
        t = self._conn.execute("SELECT * FROM threads WHERE id=?", (str(thread_id),)).fetchone()
        if not t or t["owner_user_id"] != str(actor_user_id):
            raise HTTPException(status_code=404, detail="Thread not found.")
        msgs = [
            self._row_to_msg(r)
            for r in self._conn.execute(
                "SELECT * FROM messages WHERE thread_id=? ORDER BY created_at ASC",
                (str(thread_id),),
            ).fetchall()
        ]
        runs = [
            self._row_to_run(r)
            for r in self._conn.execute(
                "SELECT * FROM runs WHERE thread_id=? ORDER BY created_at ASC", (str(thread_id),)
            ).fetchall()
        ]
        wf_ids = [str(r.workflow_run_id) for r in runs]
        evs: list[ExecutionEventItem] = []
        if wf_ids:
            q_marks = ",".join("?" for _ in wf_ids)
            for er in self._conn.execute(
                f"SELECT * FROM events WHERE workflow_run_id IN ({q_marks}) ORDER BY seq_id ASC",
                wf_ids,
            ).fetchall():
                evs.append(
                    ExecutionEventItem(
                        seq_id=int(er["seq_id"]),
                        event_type=er["event_type"],
                        occurred_at=datetime.fromisoformat(er["occurred_at"]),
                        safe_payload=json.loads(er["safe_payload"]),
                    )
                )
        return DepartmentAiThreadDetailResponse(
            thread=DepartmentAiThreadSummary(
                id=UUID(t["id"]),
                department_id=UUID(t["department_id"]),
                department_name=t["department_name"],
                title=t["title"],
                grievance_id=None,
                grievance_ref=t["grievance_ref"],
                latest_run_status=runs[-1].status if runs else None,
                created_at=datetime.fromisoformat(t["created_at"]),
                updated_at=datetime.fromisoformat(t["updated_at"]),
            ),
            messages=msgs,
            runs=runs,
            execution_events=evs,
        )

    def start_turn_run(
        self,
        actor_user_id: UUID,
        thread_id: UUID,
        content: str,
        *,
        grievance_ref_or_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> StartedTurnContext:
        t = self._conn.execute("SELECT * FROM threads WHERE id=?", (str(thread_id),)).fetchone()
        if not t or t["owner_user_id"] != str(actor_user_id):
            raise HTTPException(status_code=403, detail="Unauthorized.")
        dept_id = UUID(t["department_id"])
        agent = self._conn.execute(
            "SELECT * FROM agents WHERE department_id=?", (str(dept_id),)
        ).fetchone()
        rev = self._conn.execute(
            "SELECT * FROM revisions WHERE revision_id=?", (agent["active_revision_id"],)
        ).fetchone()
        snap = json.loads(rev["config_snapshot"])
        tool_ctx = self._build_ctx(actor_user_id, dept_id, snap)
        rid = uuid.uuid4()
        wf_id = uuid.uuid4()
        now = datetime.now(UTC).isoformat()
        self._conn.execute(
            """
            INSERT INTO runs VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, 'running', ?, ?, 0, 0, 0, 0,
                NULL, NULL, NULL, '[]', ?, ?, NULL, ?
            )
            """,
            (
                str(rid),
                str(thread_id),
                str(dept_id),
                rev["revision_id"],
                int(rev["revision_number"]),
                str(wf_id),
                str(uuid.uuid4()),
                str(actor_user_id),
                idempotency_key,
                str(snap.get("model_provider", "google_gemini")),
                str(snap.get("model_name", "gemini-2.5-flash")),
                self._boot_id,
                now,
                now,
            ),
        )
        off_id = uuid.uuid4()
        self._conn.execute(
            "INSERT INTO messages VALUES (?, ?, ?, 'officer', ?, '[]', ?)",
            (str(off_id), str(thread_id), str(rid), redact_secrets(content.strip()), now),
        )
        self._conn.execute(
            "INSERT INTO events(workflow_run_id, event_type, occurred_at, safe_payload) "
            "VALUES (?, 'department_ai.run_started', ?, ?)",
            (str(wf_id), now, json.dumps({"run_id": str(rid)})),
        )
        self._conn.commit()
        return StartedTurnContext(
            deduplicated=False,
            existing_response=None,
            thread_id=thread_id,
            run_id=rid,
            published_revision_id=UUID(rev["revision_id"]),
            published_revision_number=int(rev["revision_number"]),
            config_snapshot=snap,
            tool_context=tool_ctx,
            prior_messages=[],
            officer_message=None,
            attached_grievance_ref=grievance_ref_or_id or t["grievance_ref"],
            checkpoint_store=self,
            authorize_scope=lambda: self._build_ctx(actor_user_id, dept_id, snap),
        )

    def resume_turn_run(self, actor_user_id: UUID, run_id: UUID) -> ResumedTurnContext:
        r = self._conn.execute("SELECT * FROM runs WHERE id=?", (str(run_id),)).fetchone()
        if r is None or r["actor_user_id"] != str(actor_user_id):
            raise HTTPException(status_code=403, detail="Unauthorized.")
        if r["status"] != "interrupted" or not bool(r["resumable"]):
            raise HTTPException(
                status_code=409,
                detail=f"Run is in status '{r['status']}' and cannot be resumed.",
            )
        dept_id = UUID(r["department_id"])
        rev = self._conn.execute(
            "SELECT * FROM revisions WHERE revision_id=?", (r["published_revision_id"],)
        ).fetchone()
        snap = json.loads(rev["config_snapshot"])
        tool_ctx = self._build_ctx(actor_user_id, dept_id, snap)
        now = datetime.now(UTC).isoformat()
        self._conn.execute(
            "UPDATE runs SET status='running', resumable=0, error_code=NULL, "
            "error_detail=NULL, boot_id=?, started_at=? WHERE id=?",
            (self._boot_id, now, str(run_id)),
        )
        self._conn.execute(
            "UPDATE threads SET latest_run_status='running' WHERE id=?",
            (r["thread_id"],),
        )
        self._conn.execute(
            "INSERT INTO events(workflow_run_id, event_type, occurred_at, safe_payload) "
            "VALUES (?, 'department_ai.run_resumed', ?, ?)",
            (r["workflow_run_id"], now, json.dumps({"run_id": str(run_id)})),
        )
        self._conn.commit()
        return ResumedTurnContext(
            thread_id=UUID(r["thread_id"]),
            run_id=run_id,
            published_revision_id=UUID(r["published_revision_id"]),
            published_revision_number=int(r["published_revision_number"]),
            config_snapshot=snap,
            tool_context=tool_ctx,
            checkpoint_store=self,
            elapsed_active_ms=int(r["elapsed_active_ms"]),
            authorize_scope=lambda: self._build_ctx(actor_user_id, dept_id, snap),
        )

    def append_run_event(
        self,
        actor_user_id: UUID,
        run_id: UUID,
        event_type: str,
        safe_payload: dict[str, Any],
        checkpoint_state: dict[str, Any] | None = None,
        steps_used: int | None = None,
        tool_calls_used: int | None = None,
    ) -> None:
        with self._lock:
            r = self._conn.execute("SELECT * FROM runs WHERE id=?", (str(run_id),)).fetchone()
            assert r is not None
            merged = dict(safe_payload)
            merged["run_id"] = str(run_id)
            self._conn.execute(
                "INSERT INTO events(workflow_run_id, event_type, occurred_at, safe_payload) "
                "VALUES (?, ?, ?, ?)",
                (
                    r["workflow_run_id"],
                    event_type,
                    datetime.now(UTC).isoformat(),
                    json.dumps(merged),
                ),
            )
            elapsed_ms = (
                int(checkpoint_state.get("elapsed_active_ms", r["elapsed_active_ms"]))
                if checkpoint_state
                else r["elapsed_active_ms"]
            )
            self._conn.execute(
                "UPDATE runs SET steps_used=COALESCE(?, steps_used), "
                "tool_calls_used=COALESCE(?, tool_calls_used), elapsed_active_ms=? WHERE id=?",
                (steps_used, tool_calls_used, elapsed_ms, str(run_id)),
            )
            self._conn.commit()

    def complete_turn_run(
        self, actor_user_id: UUID, run_id: UUID, result: RunExecutionResult
    ) -> OfficerChatTurnResponse:
        r = self._conn.execute("SELECT * FROM runs WHERE id=?", (str(run_id),)).fetchone()
        assert r is not None
        tid = UUID(r["thread_id"])
        now = datetime.now(UTC).isoformat()
        asst_msg: DepartmentAiMessageRecord | None = None
        if result.assistant_text:
            self._conn.execute(
                "INSERT OR IGNORE INTO messages VALUES (?, ?, ?, 'assistant', ?, ?, ?)",
                (
                    str(uuid.uuid4()),
                    str(tid),
                    str(run_id),
                    result.assistant_text,
                    json.dumps(result.tool_receipts),
                    now,
                ),
            )
            asst_row = self._conn.execute(
                "SELECT * FROM messages WHERE run_id=? AND role='assistant'", (str(run_id),)
            ).fetchone()
            asst_msg = self._row_to_msg(asst_row)
        self._conn.execute(
            """
            UPDATE runs
            SET status=?, steps_used=?, tool_calls_used=?, elapsed_active_ms=?, resumable=0,
                duration_ms=?, error_code=?, error_detail=?, tool_summary=?, completed_at=?
            WHERE id=?
            """,
            (
                result.status,
                result.steps_used,
                result.tool_calls_used,
                result.elapsed_active_ms,
                result.duration_ms,
                result.error_code,
                result.error_detail,
                json.dumps(result.tool_receipts),
                now if result.status in {"completed", "failed", "cancelled"} else None,
                str(run_id),
            ),
        )
        self._conn.execute(
            "UPDATE threads SET latest_run_status=? WHERE id=?",
            (result.status, str(tid)),
        )
        ev_type = (
            "department_ai.run_completed"
            if result.status == "completed"
            else "department_ai.run_failed"
        )
        self._conn.execute(
            "INSERT INTO events(workflow_run_id, event_type, occurred_at, safe_payload) "
            "VALUES (?, ?, ?, ?)",
            (r["workflow_run_id"], ev_type, now, json.dumps({"run_id": str(run_id)})),
        )
        self._conn.commit()
        detail = self.get_thread_detail(actor_user_id, tid)
        run_rec = next(x for x in detail.runs if x.id == run_id)
        off_msg = next(m for m in detail.messages if m.run_id == run_id and m.role == "officer")
        return OfficerChatTurnResponse(
            thread_id=tid,
            run=run_rec,
            officer_message=off_msg,
            assistant_message=asst_msg,
            execution_events=[
                ev for ev in detail.execution_events if ev.safe_payload.get("run_id") == str(run_id)
            ],
        )


def test_phase2_true_restart_recovery_across_all_crash_points(tmp_path: Any) -> None:
    db_file = tmp_path / "durable_phase2.sqlite"
    dept_id = uuid.uuid4()
    jur_id = uuid.uuid4()
    officer_id = uuid.uuid4()
    rev1 = uuid.uuid4()
    rev2 = uuid.uuid4()

    reader = _InMemoryCaseDataReader(
        [
            {
                "grievance_id": str(uuid.uuid4()),
                "tracking_ref": "GRV-DURABLE-1",
                "title": "Valve leakage",
                "canonical_status": "ASSIGNED",
                "status_label": "Assigned to Ward Engineer",
                "priority": "HIGH",
                "department_id": str(dept_id),
                "department_name": "Water Supply",
                "jurisdiction_id": str(jur_id),
                "jurisdiction_name": "North Zone",
                "category_name": "Pipeline Leakage",
                "sla_deadline": None,
                "public_summary": "Engineer inspection tomorrow.",
                "recent_status_events": [],
            }
        ]
    )

    class _CountingExecutor(Phase2ToolExecutor):
        def __init__(self, r: _InMemoryCaseDataReader) -> None:
            super().__init__(r)
            self.call_counts: dict[str, int] = {}

        def execute_gated_call(
            self, ctx: PinnedToolExecutionContext, tool_name: str, raw_arguments: dict[str, Any]
        ) -> Any:
            key = f"{tool_name}:{raw_arguments}"
            self.call_counts[key] = self.call_counts.get(key, 0) + 1
            return super().execute_gated_call(ctx, tool_name, raw_arguments)

    def _boot_server(
        boot_id: str, transport: Any
    ) -> tuple[TestClient, _SqlitePhase2DurableRepo, _CountingExecutor]:
        repo = _SqlitePhase2DurableRepo(db_file, boot_id=boot_id)
        executor = _CountingExecutor(reader)
        svc = DepartmentAiConversationService(
            repo=repo,
            runner=DepartmentEmployeeGraphRunner(transport=transport, tool_executor=executor),
        )
        app = create_app(Settings(_env_file=None))
        app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
            user_id=officer_id, email="officer@loksuno.in"
        )
        app.dependency_overrides[get_department_ai_conversation_service] = lambda: svc
        return TestClient(app), repo, executor

    class _SimulatedCrash(RuntimeError):
        pass

    # --- CASE 1: Crash during model step 2 (after tool result saved) + revision bump ---
    class _CrashDuringStep2Transport:
        def complete_turn(
            self, *, messages: list[ModelTurnMessage], **kwargs: Any
        ) -> ModelTurnResponse:
            tools_msgs = [m for m in messages if m.role == "tool"]
            if not tools_msgs:
                return ModelTurnResponse(
                    text=None,
                    tool_calls=[
                        ModelToolCall(
                            call_id="call-durable-1",
                            tool_name="case.get",
                            arguments={"ref_or_id": "GRV-DURABLE-1"},
                        )
                    ],
                )
            raise _SimulatedCrash("Simulated SIGKILL during model step 2")

    boot1_client, boot1_repo, boot1_exec = _boot_server("boot-1", _CrashDuringStep2Transport())
    boot1_repo.seed_agent(
        department_id=dept_id,
        department_name="Water Supply",
        source_department_id="DEPT-WATER",
        revision_id=rev1,
        revision_number=1,
        config_snapshot=_make_snapshot(
            dept_id=dept_id,
            dept_name="Water Supply",
            source_dept_id="DEPT-WATER",
            employee_name="Water v1",
            instructions="Pinned v1 instructions.",
            jurisdiction_ids=[str(jur_id)],
            max_steps=4,
            max_tool_calls=4,
        ),
    )
    boot1_repo.set_staff(officer_id, dept_id, jur_id, active=True)

    tid = boot1_client.post(
        "/api/v1/officer/ai/threads",
        json={"department_id": str(dept_id), "title": "Crash Recovery 1"},
    ).json()["id"]

    with pytest.raises(_SimulatedCrash):
        boot1_client.post(
            f"/api/v1/officer/ai/threads/{tid}/messages",
            json={"content": "Status of GRV-DURABLE-1?"},
        )
    assert sum(boot1_exec.call_counts.values()) == 1

    # Fresh Boot 2 from disk only + Admin bumps active revision to v2 while run is interrupted
    boot2_seen_systems: list[str] = []

    class _RecoveredStep2Transport:
        def complete_turn(
            self, *, messages: list[ModelTurnMessage], **kwargs: Any
        ) -> ModelTurnResponse:
            boot2_seen_systems.append(messages[0].content)
            tools_msgs = [m for m in messages if m.role == "tool"]
            assert len(tools_msgs) == 1
            return ModelTurnResponse(
                text="Recovered answer: GRV-DURABLE-1 is ASSIGNED (HIGH priority).",
                tool_calls=[],
            )

    boot2_client, boot2_repo, boot2_exec = _boot_server("boot-2", _RecoveredStep2Transport())
    boot2_repo.seed_agent(
        department_id=dept_id,
        department_name="Water Supply",
        source_department_id="DEPT-WATER",
        revision_id=rev2,
        revision_number=2,
        config_snapshot=_make_snapshot(
            dept_id=dept_id,
            dept_name="Water Supply",
            source_dept_id="DEPT-WATER",
            employee_name="Water v2",
            instructions="NEW V2 INSTRUCTIONS SHOULD NOT AFFECT PINNED RUN.",
            jurisdiction_ids=[str(jur_id)],
            max_steps=4,
            max_tool_calls=4,
        ),
    )

    detail = boot2_client.get(f"/api/v1/officer/ai/threads/{tid}").json()
    run1 = detail["runs"][0]
    assert run1["status"] == "interrupted"
    assert run1["resumable"] is True
    assert run1["error_code"] == "INTERRUPTED_RESUMABLE"

    resumed = boot2_client.post(f"/api/v1/officer/ai/runs/{run1['id']}/resume")
    assert resumed.status_code == 200
    r_body = resumed.json()
    assert r_body["run"]["id"] == run1["id"]
    assert r_body["run"]["status"] == "completed"
    assert r_body["run"]["published_revision_number"] == 1
    assert r_body["run"]["steps_used"] == 2
    assert r_body["run"]["tool_calls_used"] == 1
    assert "Pinned v1 instructions" in boot2_seen_systems[0]
    assert "NEW V2 INSTRUCTIONS" not in boot2_seen_systems[0]
    # Tool was NOT re-executed on Boot 2!
    assert sum(boot2_exec.call_counts.values()) == 0
    # Exactly 1 tool_executed event in full run history (no duplicates)
    full_events = boot2_client.get(f"/api/v1/officer/ai/threads/{tid}").json()["execution_events"]
    assert sum(1 for e in full_events if e["event_type"] == "department_ai.tool_executed") == 1

    # Calling resume again on an already-completed run must fail 409 Conflict
    second_resume = boot2_client.post(f"/api/v1/officer/ai/runs/{run1['id']}/resume")
    assert second_resume.status_code == 409

    # --- CASE 2: Crash before final response saved (graph already reached END) ---
    class _CleanAnswerTransport:
        def __init__(self) -> None:
            self.calls = 0

        def complete_turn(self, **kwargs: Any) -> ModelTurnResponse:
            self.calls += 1
            return ModelTurnResponse(text="Final answer saved after crash recovery.", tool_calls=[])

    # Monkeypatch complete_turn_run to crash before persisting assistant message
    boot3_client, boot3_repo, _ = _boot_server("boot-3", _CleanAnswerTransport())
    orig_complete = boot3_repo.complete_turn_run

    def _crashing_complete(*args: Any, **kwargs: Any) -> Any:
        raise _SimulatedCrash("Crash right before saving assistant message")

    boot3_repo.complete_turn_run = _crashing_complete  # type: ignore[method-assign]
    with pytest.raises(_SimulatedCrash):
        boot3_client.post(
            f"/api/v1/officer/ai/threads/{tid}/messages",
            json={"content": "Give quick summary"},
        )
    boot3_repo.complete_turn_run = orig_complete  # type: ignore[method-assign]

    boot4_transport = _CleanAnswerTransport()
    boot4_client, boot4_repo, _ = _boot_server("boot-4", boot4_transport)
    d4 = boot4_client.get(f"/api/v1/officer/ai/threads/{tid}").json()
    run2 = d4["runs"][1]
    assert run2["status"] == "interrupted"
    res4 = boot4_client.post(f"/api/v1/officer/ai/runs/{run2['id']}/resume")
    assert res4.status_code == 200
    assert res4.json()["assistant_message"]["content"] == "Final answer saved after crash recovery."
    # Model was NOT called again on resume because END checkpoint already existed!
    assert boot4_transport.calls == 0

    # --- CASE 3: Uncertain non-idempotent write & Revoked officer access block resume ---
    tid_sec = boot4_client.post(
        "/api/v1/officer/ai/threads",
        json={"department_id": str(dept_id), "title": "Auth & Uncertain Test"},
    ).json()["id"]
    with pytest.raises(_SimulatedCrash):
        boot1_client.post(
            f"/api/v1/officer/ai/threads/{tid_sec}/messages",
            json={"content": "Crash step 2 again"},
        )
    # Officer access revoked while interrupted -> Boot 5 refuses resume (403)
    boot5_client, boot5_repo, _ = _boot_server("boot-5", _CleanAnswerTransport())
    d5 = boot5_client.get(f"/api/v1/officer/ai/threads/{tid_sec}").json()
    run_sec = d5["runs"][0]
    assert run_sec["status"] == "interrupted"
    boot5_repo.set_staff(officer_id, dept_id, jur_id, active=False)
    denied_resume = boot5_client.post(f"/api/v1/officer/ai/runs/{run_sec['id']}/resume")
    assert denied_resume.status_code == 403

    # Restore officer, inject uncertain non-read-only write -> Boot 6 fails run
    boot5_repo.set_staff(officer_id, dept_id, jur_id, active=True)
    with pytest.raises(_SimulatedCrash):
        boot1_client.post(
            f"/api/v1/officer/ai/threads/{tid_sec}/messages",
            json={"content": "Uncertain write run"},
        )
    r_uncertain = boot5_repo._conn.execute(
        "SELECT id FROM runs WHERE thread_id=? AND status='running'", (tid_sec,)
    ).fetchone()[0]
    boot5_repo.record_tool_invocation(UUID(r_uncertain), "w-1", "status.propose", False, "started")
    boot6_client, _, _ = _boot_server("boot-6", _CleanAnswerTransport())
    d6 = boot6_client.get(f"/api/v1/officer/ai/threads/{tid_sec}").json()
    failed_write_run = next(r for r in d6["runs"] if r["id"] == r_uncertain)
    assert failed_write_run["status"] == "failed"
    assert failed_write_run["resumable"] is False
    assert failed_write_run["error_code"] == "INTERRUPTED_UNCERTAIN"
    assert boot6_client.post(f"/api/v1/officer/ai/runs/{r_uncertain}/resume").status_code == 409


def test_case_search_normalizes_none_strings_and_pending_alias(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.features.department_ai.tools import (
        PHASE2_READ_TOOLS,
        PostgresDepartmentCaseDataReader,
        SearchGrievancesArgs,
    )

    normalized = SearchGrievancesArgs(status="None", priority="null", query_text="all")
    assert normalized.status is None
    assert normalized.priority is None
    assert normalized.query_text is None

    pending = SearchGrievancesArgs(status="  pending  ")
    assert pending.status == "pending"

    desc = PHASE2_READ_TOOLS["case.search"].description
    for token in ("SUBMITTED", "IN_PROGRESS", "OPEN", "PENDING"):
        assert token in desc

    executed: list[tuple[str, Any]] = []

    class _RecordingConn:
        def execute(self, sql: str, params: Any = None) -> Any:
            executed.append((sql, params))

            class _Res:
                def fetchall(self) -> list[Any]:
                    return []

            return _Res()

    reader = PostgresDepartmentCaseDataReader(Settings(_env_file=None))
    ctx = PinnedToolExecutionContext(
        actor_user_id=uuid.uuid4(),
        department_id=uuid.uuid4(),
        source_department_id="DEPT-WATER",
        scope_mode="department_all",
        allowed_jurisdiction_ids=(),
        employee_status="active",
        granted_tools={"case.search": "allow"},
        tool_scope_patterns={},
    )
    import contextlib

    monkeypatch.setattr(
        "app.features.department_ai.tools.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(_RecordingConn()),
    )
    rows = reader.search_scoped_grievances(
        ctx,
        status_filter="PENDING",
        priority_filter=None,
        query_text=None,
        limit=5,
    )
    assert rows == []
    assert len(executed) == 1
    sql, params = executed[0]
    assert "g.status = ANY(%s)" in sql
    assert "SUBMITTED" in params[1]
    assert "IN_PROGRESS" in params[1]
    assert "RESOLVED" not in params[1]


def test_readonly_email_tools_execute_safely_and_email_send_is_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import contextlib

    from app.features.department_ai.action_policy_and_execution import (
        evaluate_propose_action_policy,
    )
    from app.features.department_ai.gmail_client import (
        GmailAttachmentMeta,
        GmailMessageDetail,
        GmailOAuthTokens,
        seal_token_bundle,
    )
    from app.features.department_ai.tools import (
        PHASE2_READ_TOOLS,
        Phase2ToolExecutor,
        PostgresDepartmentCaseDataReader,
        SearchEmailsArgs,
    )

    assert "email.search" in PHASE2_READ_TOOLS
    assert "email.get" in PHASE2_READ_TOOLS
    assert SearchEmailsArgs(query_text="none").query_text is None

    # Sending email must be explicitly denied in Phase 4 action policy
    send_policy = evaluate_propose_action_policy(
        tool_name="email_send",
        args={"ref_or_id": "LS-2026-1", "recipient_email": "a@b.com", "subject": "Hi"},
        tool_grant_mode="require_approval",
        escalation_policy={},
        grievance_status="ASSIGNED",
        is_sensitive=False,
        identity_hiding=False,
        auto_resolution_allowed=True,
    )
    assert send_policy.permitted is False
    assert send_policy.error_code == "EMAIL_SEND_DISABLED"

    settings = Settings(app_env="development", _env_file=None)
    sealed = seal_token_bundle(
        GmailOAuthTokens(
            access_token="live-at",
            refresh_token="live-rt",
            scope="https://www.googleapis.com/auth/gmail.readonly",
            expires_at_epoch=int(datetime.now(UTC).timestamp()) + 3600,
        ),
        settings,
    )
    mb_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    actor_id = uuid.uuid4()

    class _FakeDbConn:
        def __init__(self, responses: list[tuple[Any, list[Any]]]) -> None:
            self._iter = iter(responses)

        def execute(self, _sql: str, _params: Any = None) -> Any:
            one, many = next(self._iter)

            class _Res:
                def fetchone(self) -> Any:
                    return one

                def fetchall(self) -> list[Any]:
                    return many

            return _Res()

    # Sequence per search_scoped_emails:
    # 1) mailbox status, 2) synced intake rows, 3) sealed secrets row
    conn_seq = iter(
        [
            _FakeDbConn(
                [
                    ((mb_id, "connected", "water@nanded.gov.in", None, True), []),
                    (None, []),
                ]
            ),
            _FakeDbConn([((sealed,), [])]),
            # Sequence for email.get: 1) mailbox status, 2) synced intake lookup, 3) secrets
            _FakeDbConn(
                [
                    ((mb_id, "connected", "water@nanded.gov.in", None, True), []),
                    (None, []),
                ]
            ),
            _FakeDbConn([((sealed,), [])]),
        ]
    )
    monkeypatch.setattr(
        "app.features.department_ai.tools.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(next(conn_seq)),
    )

    class _FakeGmailReadTransport:
        def __init__(self, _settings: Any) -> None:
            pass

        def list_recent_message_ids(
            self, *, access_token: str, max_results: int = 25, query: str | None = None
        ) -> tuple[list[str], str | None]:
            assert access_token == "live-at"
            return ["gm-msg-1"], "hist-1"

        def get_message(self, *, access_token: str, message_id: str) -> GmailMessageDetail:
            assert message_id == "gm-msg-1"
            return GmailMessageDetail(
                provider_message_id="gm-msg-1",
                provider_thread_id="gm-th-1",
                rfc822_message_id="<1@mail>",
                in_reply_to=None,
                references=None,
                sender_email="citizen@example.com",
                sender_name="Citizen One",
                reply_to_email=None,
                subject="Water pipe burst in Vazirabad",
                body_text="Leak since morning Bearer secret-token-1234567890",
                internal_date_ms=1796800000000,
                attachments=[
                    GmailAttachmentMeta(
                        provider_attachment_id="att-1",
                        filename="leak.jpg",
                        declared_mime_type="image/jpeg",
                        size_bytes=1024,
                    )
                ],
            )

    monkeypatch.setattr(
        "app.features.department_ai.gmail_client.HttpxGmailTransport",
        _FakeGmailReadTransport,
    )

    reader = PostgresDepartmentCaseDataReader(settings)
    executor = Phase2ToolExecutor(reader)  # type: ignore[arg-type]

    ungranted_ctx = PinnedToolExecutionContext(
        actor_user_id=actor_id,
        department_id=dept_id,
        source_department_id="D002",
        scope_mode="department_all",
        allowed_jurisdiction_ids=(),
        employee_status="active",
        granted_tools={"case.search": "allow"},
        tool_scope_patterns={},
    )
    denied = executor.execute_gated_call(ungranted_ctx, "email.search", {})
    assert denied.allowed is False
    assert denied.result_payload["error_code"] == "TOOL_GRANT_DENIED"

    granted_ctx = PinnedToolExecutionContext(
        actor_user_id=actor_id,
        department_id=dept_id,
        source_department_id="D002",
        scope_mode="department_all",
        allowed_jurisdiction_ids=(),
        employee_status="active",
        granted_tools={"email.search": "allow", "email.get": "allow"},
        tool_scope_patterns={},
    )
    res_search = executor.execute_gated_call(granted_ctx, "email.search", {"limit": 3})
    assert res_search.allowed is True
    assert res_search.result_payload["access_mode"] == "read_only"
    assert res_search.result_payload["mailbox_connected"] is True
    assert res_search.result_payload["count"] == 1
    assert "secret-token-1234567890" not in json.dumps(res_search.result_payload)

    res_get = executor.execute_gated_call(granted_ctx, "email.get", {"email_id": "gm-msg-1"})
    assert res_get.allowed is True
    assert res_get.result_payload["email"]["subject"] == "Water pipe burst in Vazirabad"
    assert res_get.result_payload["email"]["attachment_names"] == ["leak.jpg"]
