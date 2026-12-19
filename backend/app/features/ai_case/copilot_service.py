"""B06: Officer Investigation Copilot & B-owned Officer SOP Retrieval Service."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException, status
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.ai_case.contracts import (
    CaseDomainToolName,
    OfficerCopilotBrief,
)
from app.features.ai_case.runtime import (
    ActorScope,
    CaseExecutionContext,
    CaseIntelligenceOrchestrator,
    RegisteredTool,
)
from app.features.officer_dashboard.service import (
    pick_primary_role,
    resolve_staff_scopes,
)

# B06 owns its officer-facing SOP knowledge base (independent of Developer A's A02 RAG).
OFFICER_SOP_CATALOGUE: dict[str, list[dict[str, str]]] = {
    "DEPT-ROADS": [
        {
            "sop_id": "SOP-ROADS-01",
            "title": "Arterial Pothole Inspection & Cold-Mix Patching",
            "guidance": "Verify GPS pin, capture depth measurement photo, and schedule patch crew.",
        },
    ],
    "DEPT-WATER": [
        {
            "sop_id": "SOP-WATER-01",
            "title": "Main-Line Leakage Isolation & Pressure Check",
            "guidance": "Dispatch valve technician within 4 hours; record water loss estimate.",
        },
    ],
    "DEPT-SANITATION": [
        {
            "sop_id": "SOP-SAN-01",
            "title": "Blocked Drain Desilting & Hygiene Clearance",
            "guidance": "Inspect manhole blockage, clear silt, and attach post-clearance photo.",
        },
    ],
    "DEPT-ELECTRICAL": [
        {
            "sop_id": "SOP-ELEC-01",
            "title": "Streetlight Feeder & Pole Fault Protocol",
            "guidance": "Check feeder MCB and lamp ballast; isolate exposed wiring immediately.",
        },
    ],
}


class CopilotBriefRequest(BaseModel):
    """Input payload for B06 officer investigation brief."""

    grievance_id: str = Field(..., min_length=1, max_length=128)
    assigned_officer_user_id: str | None = Field(default=None, max_length=128)
    department_code: str = Field(default="DEPT-ROADS", max_length=64)
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=5, max_length=5000)
    timeline_events: list[str] = Field(default_factory=list)
    internal_notes: list[str] = Field(default_factory=list)
    evidence_summaries: list[str] = Field(default_factory=list)
    draft_reply_tone: str = Field(default="formal_citizen_update", max_length=64)


def retrieve_officer_sops(department_code: str) -> list[dict[str, str]]:
    """Retrieve B06 officer SOPs for a department."""
    return OFFICER_SOP_CATALOGUE.get(
        department_code,
        [
            {
                "sop_id": "SOP-GEN-01",
                "title": "Standard Field Verification Protocol",
                "guidance": "Review citizen evidence, log field inspection, and update case notes.",
            }
        ],
    )


_DB_DEPT_TO_SOP_CODE: dict[str, str] = {
    "D001": "DEPT-ROADS",
    "D002": "DEPT-WATER",
    "D003": "DEPT-SANITATION",
    "D004": "DEPT-ELECTRICAL",
}


def normalize_sop_department_code(
    source_department_id: str | None,
    department_name: str | None = None,
) -> str:
    """Resolve canonical SOP department key from DB department code or name."""
    raw = (source_department_id or "").strip().upper()
    if raw in _DB_DEPT_TO_SOP_CODE:
        return _DB_DEPT_TO_SOP_CODE[raw]
    if raw in OFFICER_SOP_CATALOGUE:
        return raw
    name_l = (department_name or "").strip().lower()
    if "water" in name_l:
        return "DEPT-WATER"
    if "sanit" in name_l or "waste" in name_l or "drain" in name_l:
        return "DEPT-SANITATION"
    if "elect" in name_l or "light" in name_l or "power" in name_l:
        return "DEPT-ELECTRICAL"
    if "road" in name_l or "pwd" in name_l:
        return "DEPT-ROADS"
    return raw or "DEPT-ROADS"


def authorize_copilot_sops_access(
    actor_user_id: uuid.UUID,
    requested_department_code: str,
    settings: Settings,
) -> str:
    """Verify staff assignment covers the requested department SOPs before retrieval."""
    with open_rls_transaction(actor_user_id, settings=settings) as conn:
        scopes = resolve_staff_scopes(conn, actor_user_id)
    primary_role = pick_primary_role(scopes)
    req_norm = normalize_sop_department_code(requested_department_code, requested_department_code)
    if primary_role == "admin" and any(s.department_id is None for s in scopes):
        return req_norm
    for scope in scopes:
        scope_norm = normalize_sop_department_code(scope.department_code, scope.department_name)
        req_upper = requested_department_code.strip().upper()
        req_lower = requested_department_code.strip().lower()
        if (
            req_norm == scope_norm
            or (scope.department_code and req_upper == scope.department_code.strip().upper())
            or (scope.department_name and req_lower == scope.department_name.strip().lower())
        ):
            return scope_norm
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Requested department SOPs are outside your authorized scope.",
    )


def authorize_copilot_case_context(
    actor_user_id: uuid.UUID,
    req: CopilotBriefRequest,
    settings: Settings,
) -> tuple[CaseExecutionContext, CopilotBriefRequest]:
    """Derive actor role, assignment, and department scope strictly from PostgreSQL."""
    cleaned_ref = req.grievance_id.strip()
    try:
        parsed_uuid = uuid.UUID(cleaned_ref)
        where_sql = "g.id = %s"
        lookup_param: Any = parsed_uuid
    except ValueError:
        where_sql = "UPPER(g.tracking_ref) = UPPER(%s)"
        lookup_param = cleaned_ref

    with open_rls_transaction(actor_user_id, settings=settings) as conn:
        scopes = resolve_staff_scopes(conn, actor_user_id)
        primary_role = pick_primary_role(scopes)
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT
                    g.id,
                    g.assigned_officer_id,
                    g.department_id,
                    d.source_department_id,
                    d.department_name,
                    g.jurisdiction_id,
                    g.is_sensitive
                FROM app.grievances g
                LEFT JOIN app.departments d ON d.id = g.department_id
                WHERE {where_sql}
                  AND g.deleted_at IS NULL
                LIMIT 1
                """,
                (lookup_param,),
            )
            row = cur.fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Grievance not found or outside your authorized scope.",
        )

    g_id, assigned_officer_id, dept_id, source_dept_id, dept_name, jur_id, is_sensitive = row
    in_scope = any(
        (s.role == "admin" and s.department_id is None)
        or (
            s.department_id == dept_id
            and (s.jurisdiction_id is None or s.jurisdiction_id == jur_id)
        )
        for s in scopes
    )
    if not in_scope:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Grievance is outside your department or jurisdiction scope.",
        )

    is_admin_global = any(s.role == "admin" and s.department_id is None for s in scopes)
    if bool(is_sensitive) and not is_admin_global:
        if primary_role == "officer" and str(assigned_officer_id or "") != str(actor_user_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Sensitive grievance is restricted from unassigned officers.",
            )
        if primary_role == "supervisor":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Sensitive grievance is restricted from supervisor brief generation.",
            )

    auth_assigned_str = str(assigned_officer_id) if assigned_officer_id is not None else None
    if (
        "assigned_officer_user_id" in req.model_fields_set
        and req.assigned_officer_user_id is not None
        and req.assigned_officer_user_id != auth_assigned_str
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Assigned officer identifier does not match authoritative grievance record.",
        )

    if primary_role == "officer" and auth_assigned_str != str(actor_user_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Officer is not assigned to this grievance.",
        )

    auth_dept_code = normalize_sop_department_code(
        str(source_dept_id) if source_dept_id is not None else None,
        str(dept_name) if dept_name is not None else None,
    )
    if "department_code" in req.model_fields_set:
        req_dept_raw = req.department_code.strip()
        req_dept_norm = normalize_sop_department_code(req_dept_raw, req_dept_raw)
        if (
            req_dept_norm != auth_dept_code
            and req_dept_raw.upper() != str(source_dept_id or "").strip().upper()
            and req_dept_raw.lower() != str(dept_name or "").strip().lower()
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Department code does not match authoritative grievance department.",
            )

    derived_scope = (
        ActorScope.SUPERVISOR if primary_role in {"supervisor", "admin"} else ActorScope.OFFICER
    )
    authorized_req = req.model_copy(
        update={
            "grievance_id": str(g_id),
            "assigned_officer_user_id": auth_assigned_str,
            "department_code": auth_dept_code,
        }
    )
    ctx = CaseExecutionContext(actor_user_id=str(actor_user_id), actor_scope=derived_scope)
    return ctx, authorized_req


def _handle_copilot_brief(
    inp: BaseModel,
    context: CaseExecutionContext,
    _orchestrator: CaseIntelligenceOrchestrator,
) -> OfficerCopilotBrief:
    req = CopilotBriefRequest.model_validate(inp)

    if context.actor_scope not in {ActorScope.OFFICER, ActorScope.SUPERVISOR}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active staff scope required for copilot brief.",
        )

    # Enforce officer assignment isolation: an officer can only access assigned cases
    # unless acting as supervisor.
    if context.actor_scope == ActorScope.OFFICER and (
        not req.assigned_officer_user_id or req.assigned_officer_user_id != context.actor_user_id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Officer is not assigned to this grievance.",
        )

    sops = retrieve_officer_sops(req.department_code)
    sop_refs = [f"{s['sop_id']}: {s['title']}" for s in sops]
    timeline_summary = (
        " -> ".join(req.timeline_events[-5:])
        if req.timeline_events
        else "Submitted and awaiting officer investigation."
    )
    key_facts = [
        f"Title: {req.title}",
        f"Department: {req.department_code}",
        f"Evidence items attached: {len(req.evidence_summaries)}",
    ]
    unanswered: list[str] = []
    if not req.evidence_summaries:
        unanswered.append("No analysed visual evidence attached yet; consider requesting a photo.")

    checklist = [
        "Verify citizen location and jurisdiction scope.",
        *[s["guidance"] for s in sops],
        "Record field verification evidence before proposing resolution.",
    ]

    # Strict visibility separation: NEVER include internal_notes in draft_citizen_reply.
    draft_reply = (
        f"Dear Citizen, your grievance '{req.title}' is under active review by "
        f"{req.department_code}. Our field team is conducting verification per "
        f"standard operating procedure."
    )

    return OfficerCopilotBrief(
        grievance_id=req.grievance_id,
        case_summary=(
            f"Grievance '{req.title}': {req.description[:240]} "
            f"(Internal notes count: {len(req.internal_notes)})."
        ),
        timeline_summary=timeline_summary,
        key_facts=key_facts,
        unanswered_questions=unanswered,
        investigation_checklist=checklist,
        sop_references=sop_refs,
        draft_citizen_reply=draft_reply,
        is_draft_only=True,
    )


def ensure_b06_tools_registered(orchestrator: CaseIntelligenceOrchestrator) -> None:
    """Idempotently register B06 officer copilot tools."""
    try:
        orchestrator.registry.get(CaseDomainToolName.COPILOT_SUMMARISE_CASE)
    except HTTPException:
        orchestrator.registry.register(
            RegisteredTool(
                name=CaseDomainToolName.COPILOT_SUMMARISE_CASE,
                allowed_scopes=frozenset({ActorScope.OFFICER, ActorScope.SUPERVISOR}),
                input_schema=CopilotBriefRequest,
                output_schema=OfficerCopilotBrief,
                handler=lambda inp, ctx: _handle_copilot_brief(inp, ctx, orchestrator),
                description="Generate officer investigation brief, SOP checklist, and draft reply.",
            )
        )


def generate_copilot_brief(
    orchestrator: CaseIntelligenceOrchestrator,
    req: CopilotBriefRequest,
    context: CaseExecutionContext,
) -> OfficerCopilotBrief:
    ensure_b06_tools_registered(orchestrator)
    res = orchestrator.invoke_tool(
        CaseDomainToolName.COPILOT_SUMMARISE_CASE,
        req.model_dump(),
        context,
        untrusted_text_fields=("title", "description"),
    )
    return OfficerCopilotBrief.model_validate(res)
