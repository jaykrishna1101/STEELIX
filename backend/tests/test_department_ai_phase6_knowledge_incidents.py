"""Phase 6 Department Knowledge RAG, Policy Citations, & Server-Side Incident Matching Tests."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.department_ai.cnn_image_evaluator import evaluate_cnn_image_similarity
from app.features.department_ai.embedding_client import EmbeddingTaskType, EmbeddingVector
from app.features.department_ai.incident_service import DepartmentIncidentMatchingService
from app.features.department_ai.knowledge_and_incident_schemas import (
    DepartmentKnowledgeSourceRecord,
    IncidentLinkRecordView,
    KnowledgeChunkRecord,
    KnowledgeIngestionStatus,
    ServerIncidentCandidate,
)
from app.features.department_ai.knowledge_service import DepartmentKnowledgeService
from app.features.department_ai.model_client import ModelRuntimeError
from app.features.department_ai.router import (
    get_department_incident_service,
    get_department_knowledge_service,
    router,
)
from app.features.department_ai.tools import (
    Phase2ToolExecutor,
    PinnedToolExecutionContext,
)

ADMIN_ID = UUID("11111111-1111-1111-1111-111111111111")
WATER_OFFICER_ID = UUID("22222222-2222-2222-2222-222222222222")
ROADS_OFFICER_ID = UUID("33333333-3333-3333-3333-333333333333")
WATER_DEPT_ID = UUID("aaaa1111-1111-1111-1111-111111111111")
ROADS_DEPT_ID = UUID("bbbb2222-2222-2222-2222-222222222222")
JUR_STATION_ID = UUID("cccc3333-3333-3333-3333-333333333333")
JUR_CIDCO_ID = UUID("dddd4444-4444-4444-4444-444444444444")


@dataclass
class FakeMultilingualEmbedder:
    """Semantic embedding test double projecting multilingual civic themes to shared directions."""

    provider_name: str = "google_gemini"
    model_name: str = "gemini-embedding-001"
    model_version: str = "v1beta"
    dimensions: int = 4
    configured: bool = True
    fail_next: bool = False
    malformed_next: bool = False

    def is_configured(self) -> bool:
        return self.configured

    def _vectorize(self, text: str) -> list[float]:
        low = text.lower()
        # Semantic axes: [water_pipe, pothole_road, streetlight_elec, sla_escalation]
        v = [0.05, 0.05, 0.05, 0.05]
        if any(k in low for k in ("water", "pipe", "leak", "valve", "पाण्याची", "पाईपलाईन", "पानी")):
            v[0] += 0.95
        if any(k in low for k in ("pothole", "asphalt", "tarmac", "road repair", "khadda")):
            v[1] += 0.95
        if any(k in low for k in ("streetlight", "feeder", "electrical", "pole", "bulb")):
            v[2] += 0.95
        if any(k in low for k in ("sla", "escalation", "deadline", "circular", "public policy")):
            v[3] += 0.90
        norm = math.sqrt(sum(x * x for x in v))
        return [round(x / norm, 6) for x in v]

    def embed_texts(
        self, texts: list[str], *, task_type: EmbeddingTaskType = "RETRIEVAL_DOCUMENT"
    ) -> list[EmbeddingVector]:
        if self.fail_next:
            self.fail_next = False
            raise ModelRuntimeError("MODEL_UNAVAILABLE", "Simulated embedding API timeout.")
        if self.malformed_next:
            self.malformed_next = False
            raise ModelRuntimeError(
                "INVALID_MODEL_RESPONSE", "Empty vector returned by embedding API."
            )
        return [
            EmbeddingVector(
                values=self._vectorize(t),
                provider=self.provider_name,
                model_name=self.model_name,
                model_version=self.model_version,
                dimensions=self.dimensions,
            )
            for t in texts
        ]


@dataclass
class InMemoryKnowledgeRepo:
    sources: dict[UUID, DepartmentKnowledgeSourceRecord] = field(default_factory=dict)
    chunks: dict[UUID, list[KnowledgeChunkRecord]] = field(default_factory=dict)
    staff_depts: dict[UUID, UUID] = field(
        default_factory=lambda: {WATER_OFFICER_ID: WATER_DEPT_ID, ROADS_OFFICER_ID: ROADS_DEPT_ID}
    )

    def _require_admin(self, uid: UUID) -> None:
        if uid != ADMIN_ID:
            raise HTTPException(status_code=403, detail="Platform admin required.")

    def _require_staff(self, uid: UUID, dept_id: UUID) -> None:
        if uid == ADMIN_ID:
            return
        if self.staff_depts.get(uid) != dept_id:
            raise HTTPException(status_code=403, detail="Cross-department access denied.")

    def list_sources_for_admin(
        self, actor_user_id: UUID, *, department_id: UUID | None = None
    ) -> list[DepartmentKnowledgeSourceRecord]:
        self._require_admin(actor_user_id)
        return [
            s
            for s in self.sources.values()
            if s.deleted_at is None and (department_id is None or s.department_id == department_id)
        ]

    def get_source_for_admin(
        self, actor_user_id: UUID, source_id: UUID
    ) -> DepartmentKnowledgeSourceRecord:
        self._require_admin(actor_user_id)
        return self.sources[source_id]

    def create_source(
        self,
        actor_user_id: UUID,
        *,
        department_id: UUID,
        jurisdiction_id: UUID | None,
        source_key: str,
        title: str,
        source_type: str,
        content_body: str,
        content_sha256: str,
        effective_from: datetime | None,
        effective_to: datetime | None,
        retention_until: datetime | None,
        access_classification: str,
        cross_department_readable: bool,
    ) -> DepartmentKnowledgeSourceRecord:
        self._require_admin(actor_user_id)
        now = datetime.now(UTC)
        rec = DepartmentKnowledgeSourceRecord(
            id=uuid4(),
            department_id=department_id,
            department_code="WATER" if department_id == WATER_DEPT_ID else "ROADS",
            department_name="Water Supply" if department_id == WATER_DEPT_ID else "Roads",
            jurisdiction_id=jurisdiction_id,
            source_key=source_key,
            title=title,
            source_type=source_type,  # type: ignore[arg-type]
            content_body=content_body,
            content_sha256=content_sha256,
            version=1,
            effective_from=effective_from,
            effective_to=effective_to,
            retention_until=retention_until,
            access_classification=access_classification,  # type: ignore[arg-type]
            cross_department_readable=cross_department_readable,
            ingestion_status="pending",
            created_at=now,
            updated_at=now,
        )
        self.sources[rec.id] = rec
        return rec

    def update_source(
        self,
        actor_user_id: UUID,
        source_id: UUID,
        *,
        expected_version: int,
        title: str | None,
        source_type: str | None,
        jurisdiction_id: UUID | None,
        clear_jurisdiction: bool,
        content_body: str | None,
        content_sha256: str | None,
        effective_from: datetime | None,
        effective_to: datetime | None,
        retention_until: datetime | None,
        access_classification: str | None,
        cross_department_readable: bool | None,
    ) -> DepartmentKnowledgeSourceRecord:
        self._require_admin(actor_user_id)
        cur = self.sources.get(source_id)
        if not cur or cur.deleted_at is not None:
            raise HTTPException(status_code=404, detail="Source not found.")
        if cur.version != expected_version:
            raise HTTPException(status_code=409, detail="Knowledge version conflict.")
        upd = cur.model_copy(
            update={
                "title": title or cur.title,
                "source_type": source_type or cur.source_type,
                "jurisdiction_id": None
                if clear_jurisdiction
                else (jurisdiction_id or cur.jurisdiction_id),
                "content_body": content_body or cur.content_body,
                "content_sha256": content_sha256 or cur.content_sha256,
                "effective_from": effective_from
                if effective_from is not None
                else cur.effective_from,
                "effective_to": effective_to if effective_to is not None else cur.effective_to,
                "retention_until": retention_until
                if retention_until is not None
                else cur.retention_until,
                "access_classification": access_classification or cur.access_classification,
                "cross_department_readable": (
                    cross_department_readable
                    if cross_department_readable is not None
                    else cur.cross_department_readable
                ),
                "version": cur.version + 1,
                "ingestion_status": "stale" if content_body is not None else cur.ingestion_status,
                "updated_at": datetime.now(UTC),
            }
        )
        self.sources[source_id] = upd
        return upd

    def revoke_source(
        self, actor_user_id: UUID, source_id: UUID
    ) -> DepartmentKnowledgeSourceRecord:
        self._require_admin(actor_user_id)
        self.chunks.pop(source_id, None)
        cur = self.sources[source_id]
        upd = cur.model_copy(
            update={
                "is_active": False,
                "revoked_at": datetime.now(UTC),
                "ingestion_status": "revoked",
                "chunk_count": 0,
                "version": cur.version + 1,
            }
        )
        self.sources[source_id] = upd
        return upd

    def delete_source(
        self, actor_user_id: UUID, source_id: UUID
    ) -> DepartmentKnowledgeSourceRecord:
        self._require_admin(actor_user_id)
        self.chunks.pop(source_id, None)
        cur = self.sources[source_id]
        upd = cur.model_copy(
            update={
                "is_active": False,
                "deleted_at": datetime.now(UTC),
                "ingestion_status": "deleted",
                "chunk_count": 0,
                "version": cur.version + 1,
            }
        )
        self.sources[source_id] = upd
        return upd

    def replace_source_chunks_and_status(
        self,
        *,
        source_id: UUID,
        ingestion_status: KnowledgeIngestionStatus,
        embedding_model: str | None,
        embedding_version: str | None,
        embedding_dimensions: int | None,
        chunks: list[dict[str, Any]],
        error_code: str | None = None,
        error_detail: str | None = None,
        expected_version: int | None = None,
        expected_content_sha256: str | None = None,
    ) -> DepartmentKnowledgeSourceRecord:
        cur = self.sources[source_id]
        if expected_version is not None and cur.version != expected_version:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Knowledge version conflict during indexing (expected v{expected_version}, "
                    f"found v{cur.version})."
                ),
            )
        if expected_content_sha256 is not None and cur.content_sha256 != expected_content_sha256:
            raise HTTPException(
                status_code=409,
                detail="Knowledge source content changed concurrently during indexing.",
            )
        if (
            cur.is_active
            and cur.deleted_at is None
            and cur.revoked_at is None
            and ingestion_status == "indexed"
        ):
            built = [
                KnowledgeChunkRecord(
                    id=uuid4(),
                    source_id=source_id,
                    department_id=cur.department_id,
                    jurisdiction_id=cur.jurisdiction_id,
                    chunk_index=int(c["chunk_index"]),
                    chunk_text=c["chunk_text"],
                    content_sha256=c["content_sha256"],
                    embedding_model=embedding_model,
                    embedding_version=embedding_version,
                    embedding_dimensions=embedding_dimensions,
                    embedding_values=c.get("embedding_values"),
                )
                for c in chunks
            ]
            self.chunks[source_id] = built
        else:
            self.chunks.pop(source_id, None)
            built = []
        upd = cur.model_copy(
            update={
                "ingestion_status": ingestion_status,
                "embedding_model": embedding_model,
                "embedding_version": embedding_version,
                "embedding_dimensions": embedding_dimensions,
                "chunk_count": len(built),
                "last_indexed_at": datetime.now(UTC)
                if ingestion_status == "indexed"
                else cur.last_indexed_at,
                "last_error_code": error_code,
                "last_error_detail": error_detail,
                "updated_at": datetime.now(UTC),
            }
        )
        self.sources[source_id] = upd
        return upd

    def mark_mismatched_sources_stale(
        self,
        *,
        department_id: UUID | None,
        active_model: str,
        active_version: str,
        active_dimensions: int,
    ) -> int:
        cnt = 0
        for sid, s in list(self.sources.items()):
            if department_id and s.department_id != department_id:
                continue
            if (
                s.is_active
                and s.ingestion_status == "indexed"
                and (s.embedding_model != active_model or s.embedding_version != active_version)
            ):
                self.sources[sid] = s.model_copy(update={"ingestion_status": "stale"})
                cnt += 1
        return cnt

    def list_permitted_indexed_chunks_for_staff(
        self,
        actor_user_id: UUID,
        *,
        target_department_id: UUID,
        allowed_jurisdiction_ids: tuple[UUID, ...] | None = None,
        scope_mode: str = "department_all",
    ) -> tuple[list[DepartmentKnowledgeSourceRecord], list[KnowledgeChunkRecord]]:
        self._require_staff(actor_user_id, target_department_id)
        now = datetime.now(UTC)
        permitted_sources: list[DepartmentKnowledgeSourceRecord] = []
        permitted_chunks: list[KnowledgeChunkRecord] = []
        for s in self.sources.values():
            if not s.is_active or s.deleted_at or s.revoked_at or s.ingestion_status != "indexed":
                continue
            if s.effective_from and s.effective_from > now:
                continue
            if s.effective_to and s.effective_to < now:
                continue
            if s.retention_until and s.retention_until <= now:
                continue
            if not (
                s.department_id == target_department_id
                or s.cross_department_readable
                or s.access_classification == "public_policy"
            ):
                continue
            if (
                scope_mode == "selected_jurisdictions"
                and allowed_jurisdiction_ids is not None
                and s.jurisdiction_id is not None
                and s.jurisdiction_id not in set(allowed_jurisdiction_ids)
            ):
                continue
            permitted_sources.append(s)
            permitted_chunks.extend(self.chunks.get(s.id, []))
        return permitted_sources, permitted_chunks

    def list_permitted_sources_for_staff(
        self, actor_user_id: UUID, *, department_id: UUID
    ) -> list[DepartmentKnowledgeSourceRecord]:
        self._require_staff(actor_user_id, department_id)
        return [
            s
            for s in self.sources.values()
            if s.deleted_at is None
            and (
                s.department_id == department_id
                or s.cross_department_readable
                or s.access_classification == "public_policy"
            )
        ]


@dataclass
class InMemoryIncidentRepo:
    grievances: dict[UUID, ServerIncidentCandidate] = field(default_factory=dict)
    links: dict[UUID, IncidentLinkRecordView] = field(default_factory=dict)
    staff_depts: dict[UUID, UUID] = field(
        default_factory=lambda: {WATER_OFFICER_ID: WATER_DEPT_ID, ROADS_OFFICER_ID: ROADS_DEPT_ID}
    )

    def _require_staff(self, uid: UUID, dept_id: UUID | None = None) -> None:
        if uid == ADMIN_ID:
            return
        assigned = self.staff_depts.get(uid)
        if assigned is None or (dept_id is not None and assigned != dept_id):
            raise HTTPException(status_code=403, detail="Unauthorized department staff.")

    def load_source_and_candidates(
        self,
        actor_user_id: UUID,
        *,
        ref_or_id: str,
        limit: int = 40,
        pinned_department_id: UUID | None = None,
        allowed_jurisdiction_ids: tuple[UUID, ...] | None = None,
        scope_mode: str = "department_all",
    ) -> tuple[ServerIncidentCandidate, list[ServerIncidentCandidate]]:
        cleaned = ref_or_id.strip()
        src = next(
            (
                g
                for g in self.grievances.values()
                if str(g.grievance_id) == cleaned or g.tracking_ref.upper() == cleaned.upper()
            ),
            None,
        )
        if not src:
            raise HTTPException(status_code=404, detail="Source grievance not found.")
        self._require_staff(actor_user_id, src.department_id)
        if pinned_department_id is not None and src.department_id != pinned_department_id:
            raise HTTPException(status_code=403, detail="Outside pinned department scope.")
        allowed_jurs = set(allowed_jurisdiction_ids or ())
        if scope_mode == "selected_jurisdictions" and src.jurisdiction_id not in allowed_jurs:
            raise HTTPException(status_code=403, detail="Outside pinned jurisdiction scope.")
        cands = [
            g
            for g in self.grievances.values()
            if g.grievance_id != src.grievance_id
            and g.department_id == src.department_id
            and (scope_mode != "selected_jurisdictions" or g.jurisdiction_id in allowed_jurs)
        ][:limit]
        return src, cands

    def upsert_grievance_embedding(
        self, candidate: ServerIncidentCandidate, vec: EmbeddingVector
    ) -> None:
        cur = self.grievances[candidate.grievance_id]
        self.grievances[candidate.grievance_id] = cur.model_copy(
            update={
                "existing_text_embedding": vec.values,
                "existing_embedding_model": vec.model_name,
                "existing_embedding_version": vec.model_version,
                "existing_embedding_dimensions": vec.dimensions,
            }
        )

    def list_incident_links(
        self,
        actor_user_id: UUID,
        *,
        grievance_id: UUID | None = None,
        department_id: UUID | None = None,
    ) -> list[IncidentLinkRecordView]:
        self._require_staff(actor_user_id, department_id)
        return [
            lk
            for lk in self.links.values()
            if (
                not grievance_id
                or lk.grievance_id == grievance_id
                or lk.source_grievance_id == grievance_id
            )
            and (not department_id or lk.department_id == department_id)
        ]

    def propose_incident_link(
        self,
        actor_user_id: UUID,
        *,
        source_grievance_id: UUID,
        target_grievance_id: UUID,
        incident_id: UUID | None,
        incident_title: str | None,
        match_type: str,
        similarity_score: float | None,
        signal_summary: dict[str, Any],
        explanation: str,
        model_provider: str | None,
        model_name: str | None,
        pinned_department_id: UUID | None = None,
        allowed_jurisdiction_ids: tuple[UUID, ...] | None = None,
        scope_mode: str = "department_all",
    ) -> IncidentLinkRecordView:
        src = self.grievances[source_grievance_id]
        tgt = self.grievances[target_grievance_id]
        self._require_staff(actor_user_id, src.department_id)
        if pinned_department_id is not None and (
            src.department_id != pinned_department_id or tgt.department_id != pinned_department_id
        ):
            raise HTTPException(status_code=403, detail="Outside pinned department scope.")
        if scope_mode == "selected_jurisdictions":
            allowed_jurs = set(allowed_jurisdiction_ids or ())
            if src.jurisdiction_id not in allowed_jurs or tgt.jurisdiction_id not in allowed_jurs:
                raise HTTPException(status_code=403, detail="Outside pinned jurisdiction scope.")
        now = datetime.now(UTC)
        lk = IncidentLinkRecordView(
            id=uuid4(),
            incident_id=incident_id or uuid4(),
            incident_ref="INC-2026-WATER01",
            incident_title=incident_title or src.title,
            incident_status="OPEN",
            department_id=src.department_id,
            grievance_id=tgt.grievance_id,
            tracking_ref=tgt.tracking_ref,
            grievance_status=tgt.status,
            grievance_sla_due_at=tgt.sla_due_at,
            source_grievance_id=src.grievance_id,
            link_status="PROPOSED",
            similarity_score=similarity_score,
            match_type=match_type,
            explanation=explanation,
            signal_summary=signal_summary,
            created_at=now,
            updated_at=now,
        )
        self.links[lk.id] = lk
        return lk

    def decide_incident_link(
        self,
        actor_user_id: UUID,
        link_id: UUID,
        *,
        decision: Literal["approve", "reject", "unlink"],
        note: str,
    ) -> IncidentLinkRecordView:
        cur = self.links[link_id]
        self._require_staff(actor_user_id, cur.department_id)
        status_map = {"approve": "LINKED", "reject": "REJECTED", "unlink": "UNLINKED"}
        upd = cur.model_copy(
            update={
                "link_status": status_map[decision],
                "reviewed_by_user_id": actor_user_id,
                "reviewed_at": datetime.now(UTC),
                "explanation": note or cur.explanation,
                "updated_at": datetime.now(UTC),
            }
        )
        self.links[link_id] = upd
        return upd


def _build_env() -> tuple[
    TestClient,
    InMemoryKnowledgeRepo,
    InMemoryIncidentRepo,
    FakeMultilingualEmbedder,
    DepartmentKnowledgeService,
    DepartmentIncidentMatchingService,
    dict[str, UUID],
]:
    settings = Settings(app_env="development", enable_cnn_image_similarity=False)
    embedder = FakeMultilingualEmbedder()
    k_repo = InMemoryKnowledgeRepo()
    i_repo = InMemoryIncidentRepo()
    k_svc = DepartmentKnowledgeService(repo=k_repo, embedder=embedder, settings=settings)
    i_svc = DepartmentIncidentMatchingService(repo=i_repo, embedder=embedder, settings=settings)

    actor = {"uid": ADMIN_ID}
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_department_knowledge_service] = lambda: k_svc
    app.dependency_overrides[get_department_incident_service] = lambda: i_svc
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=actor["uid"], email="staff@loksuno.gov"
    )
    return TestClient(app), k_repo, i_repo, embedder, k_svc, i_svc, actor


def test_cross_department_knowledge_isolation_versioning_revocation_and_cache() -> None:
    client, _, _, embedder, k_svc, _, actor = _build_env()

    # Non-admin refused admin knowledge create (403)
    actor["uid"] = WATER_OFFICER_ID
    assert (
        client.post(
            "/api/v1/admin/ai/knowledge",
            json={
                "department_id": str(WATER_DEPT_ID),
                "source_key": "water-valve-sop",
                "title": "Water Valve SOP",
                "source_type": "procedure",
                "content_body": "Isolate upstream main valve within 4 hours of pipe leak.",
                "access_classification": "department_private",
            },
        ).status_code
        == 403
    )

    # Admin creates distinct private knowledge for Water and Roads, plus public policy
    actor["uid"] = ADMIN_ID
    # Secret & citizen-private leakage into public_policy rejected (422)
    assert (
        client.post(
            "/api/v1/admin/ai/knowledge",
            json={
                "department_id": str(WATER_DEPT_ID),
                "source_key": "bad-public",
                "title": "Bad Public Doc",
                "source_type": "policy",
                "content_body": "Complaint LS-2026-AABBCC11 must not enter public policy.",
                "access_classification": "public_policy",
            },
        ).status_code
        == 422
    )

    water_doc = client.post(
        "/api/v1/admin/ai/knowledge",
        json={
            "department_id": str(WATER_DEPT_ID),
            "source_key": "water-valve-sop",
            "title": "Main-Line Valve Isolation Procedure",
            "source_type": "procedure",
            "content_body": "Isolate water pipe leak upstream valve and flush drinking line.",
            "access_classification": "department_private",
        },
    ).json()
    assert water_doc["ingestion_status"] == "indexed"
    assert water_doc["embedding_model"] == "gemini-embedding-001"

    roads_doc = client.post(
        "/api/v1/admin/ai/knowledge",
        json={
            "department_id": str(ROADS_DEPT_ID),
            "source_key": "roads-pothole-sop",
            "title": "Cold-Mix Asphalt Patching Rules",
            "source_type": "procedure",
            "content_body": "Measure pothole depth and compact asphalt cold-mix repair.",
            "access_classification": "department_private",
        },
    ).json()
    assert roads_doc["ingestion_status"] == "indexed"

    # Cross-department query refused (403)
    actor["uid"] = ROADS_OFFICER_ID
    assert (
        client.post(
            "/api/v1/officer/ai/knowledge/retrieve",
            json={"department_id": str(WATER_DEPT_ID), "query": "water pipe valve"},
        ).status_code
        == 403
    )

    # Water officer retrieves Water doc; Roads private doc NEVER appears
    actor["uid"] = WATER_OFFICER_ID
    hit1 = client.post(
        "/api/v1/officer/ai/knowledge/retrieve",
        json={"department_id": str(WATER_DEPT_ID), "query": "water pipe leak valve isolation"},
    ).json()
    assert hit1["reliable"] is True
    assert hit1["cache_hit"] is False
    assert [c["source_key"] for c in hit1["citations"]] == ["water-valve-sop"]

    # Repeated identical query hits cache cleanly
    hit2 = client.post(
        "/api/v1/officer/ai/knowledge/retrieve",
        json={"department_id": str(WATER_DEPT_ID), "query": "water pipe leak valve isolation"},
    ).json()
    assert hit2["cache_hit"] is True

    # Update with stale expected_version conflicts (409), valid update invalidates cache
    actor["uid"] = ADMIN_ID
    assert (
        client.put(
            f"/api/v1/admin/ai/knowledge/{water_doc['id']}",
            json={"expected_version": 99, "title": "Stale Edit"},
        ).status_code
        == 409
    )
    updated = client.put(
        f"/api/v1/admin/ai/knowledge/{water_doc['id']}",
        json={
            "expected_version": 1,
            "content_body": (
                "Close Sector water pipe isolation valve within 2 hours and test pressure."
            ),
        },
    ).json()
    assert updated["version"] == 2
    assert updated["ingestion_status"] == "indexed"

    # Revocation propagates to index & cache immediately
    revoked = client.post(f"/api/v1/admin/ai/knowledge/{water_doc['id']}/revoke").json()
    assert revoked["ingestion_status"] == "revoked"
    actor["uid"] = WATER_OFFICER_ID
    after_revoke = client.post(
        "/api/v1/officer/ai/knowledge/retrieve",
        json={"department_id": str(WATER_DEPT_ID), "query": "water pipe leak valve isolation"},
    ).json()
    assert after_revoke["reliable"] is False
    assert after_revoke["citations"] == []

    # Provider outage during index marks failed_provider honestly without fabricating chunks
    actor["uid"] = ADMIN_ID
    embedder.fail_next = True
    failed_doc = client.post(
        "/api/v1/admin/ai/knowledge",
        json={
            "department_id": str(WATER_DEPT_ID),
            "source_key": "water-outage-doc",
            "title": "Emergency Tanker Policy",
            "source_type": "policy",
            "content_body": "Deploy water tankers when supply disruption exceeds 12 hours.",
            "access_classification": "department_private",
        },
    ).json()
    assert failed_doc["ingestion_status"] == "failed_provider"
    assert failed_doc["chunk_count"] == 0

    # Reindex when model version changes recovers failed doc and upgrades stale space
    embedder.model_version = "v2beta"
    reindexed = client.post(
        f"/api/v1/admin/ai/knowledge/reindex?department_id={WATER_DEPT_ID}"
    ).json()
    assert reindexed["indexed_sources"] == 1
    assert reindexed["embedding_version"] == "v2beta"


def test_multilingual_incident_detection_same_location_separation_and_tool_execution() -> None:
    client, k_repo, i_repo, embedder, k_svc, i_svc, actor = _build_env()
    now = datetime.now(UTC)

    g_marathi_portal = uuid4()
    g_english_email = uuid4()
    g_diff_issue_same_loc = uuid4()
    sla_1 = now + timedelta(days=3)
    sla_2 = now + timedelta(days=5)

    # Same incident: Water pipe burst reported in Marathi (Portal) + English (Email) at Station Road
    i_repo.grievances[g_marathi_portal] = ServerIncidentCandidate(
        grievance_id=g_marathi_portal,
        tracking_ref="LS-2026-WTR101",
        citizen_user_id=uuid4(),
        department_id=WATER_DEPT_ID,
        jurisdiction_id=JUR_STATION_ID,
        jurisdiction_name="Station Road",
        category_id="CAT-WATER-01",
        status="SUBMITTED",
        priority="HIGH",
        title="स्टेशन रोडवर पाण्याची मुख्य पाईपलाईन फुटली",
        description="स्टेशन रोड बस स्टॉपजवळ पाण्याची पाईपलाईन फुटली असून रस्ता जलमय झाला आहे.",
        broad_locality="Station Road",
        latitude=19.1383,
        longitude=77.3210,
        sla_due_at=sla_1,
        created_at=now,
    )
    i_repo.grievances[g_english_email] = ServerIncidentCandidate(
        grievance_id=g_english_email,
        tracking_ref="LS-2026-WTR102",
        citizen_user_id=uuid4(),
        department_id=WATER_DEPT_ID,
        jurisdiction_id=JUR_STATION_ID,
        jurisdiction_name="Station Road",
        category_id="CAT-WATER-01",
        status="IN_PROGRESS",
        priority="MEDIUM",
        title="Main water supply pipe burst at Station Road",
        description="Large water pipe leaking continuously near Station Road bus stand.",
        broad_locality="Station Road",
        latitude=19.1384,
        longitude=77.3211,
        sla_due_at=sla_2,
        created_at=now - timedelta(hours=3),
    )
    # Different incident at the EXACT same location (Station Road): Streetlight electrical pole
    # issue
    i_repo.grievances[g_diff_issue_same_loc] = ServerIncidentCandidate(
        grievance_id=g_diff_issue_same_loc,
        tracking_ref="LS-2026-ELC999",
        citizen_user_id=uuid4(),
        department_id=WATER_DEPT_ID,
        jurisdiction_id=JUR_STATION_ID,
        jurisdiction_name="Station Road",
        category_id="CAT-ELEC-01",
        status="SUBMITTED",
        priority="HIGH",
        title="Broken streetlight feeder pole near Station Road bus stop",
        description="Streetlight pole exposed electrical feeder wires near bus stop.",
        broad_locality="Station Road",
        latitude=19.1383,
        longitude=77.3210,
        sla_due_at=now + timedelta(days=2),
        created_at=now - timedelta(minutes=20),
    )

    actor["uid"] = WATER_OFFICER_ID
    detect_res = client.post(
        "/api/v1/officer/ai/incidents/detect",
        json={"grievance_ref_or_id": "LS-2026-WTR101", "limit": 5},
    )
    assert detect_res.status_code == 200
    body = detect_res.json()
    assert body["semantic_mode"] == "embedding_vector"
    assert body["image_similarity_enabled"] is False
    assert body["preserve_individual_references"] is True

    # English email water leak matches Marathi portal complaint; streetlight at SAME spot is
    # excluded!
    matched_refs = {s["target_tracking_ref"]: s for s in body["suggestions"]}
    assert "LS-2026-WTR102" in matched_refs
    assert "LS-2026-ELC999" not in matched_refs
    sug = matched_refs["LS-2026-WTR102"]
    assert sug["match_type"] == "multi_citizen_same_incident"
    assert sug["is_ai_suggestion"] is True
    assert "multilingual_semantic_match" in sug["matched_signals"]

    # Seed department knowledge and execute Employee Tools via Phase2ToolExecutor gate
    actor["uid"] = ADMIN_ID
    client.post(
        "/api/v1/admin/ai/knowledge",
        json={
            "department_id": str(WATER_DEPT_ID),
            "source_key": "water-burst-sop",
            "title": "Water Pipe Rupture Dispatch SOP",
            "source_type": "procedure",
            "content_body": "Shut distribution valve within 4 hours when water pipe burst occurs.",
            "access_classification": "department_private",
        },
    )

    executor = Phase2ToolExecutor(
        reader=None,  # type: ignore[arg-type]
        knowledge_service=k_svc,
        incident_service=i_svc,
    )
    granted_ctx = PinnedToolExecutionContext(
        actor_user_id=WATER_OFFICER_ID,
        department_id=WATER_DEPT_ID,
        source_department_id="WATER",
        scope_mode="department_all",
        allowed_jurisdiction_ids=(),
        employee_status="active",
        granted_tools={
            "knowledge.retrieve": "allow",
            "detect_related_incidents": "allow",
            "incident.propose_link": "allow",
        },
        tool_scope_patterns={},
    )
    rag_out = executor.execute_gated_call(
        granted_ctx, "knowledge.retrieve", {"query": "water pipe burst valve", "top_k": 3}
    )
    assert rag_out.allowed is True
    assert len(rag_out.result_payload["citations"]) == 1

    # Denied if ungranted!
    denied_ctx = PinnedToolExecutionContext(
        actor_user_id=WATER_OFFICER_ID,
        department_id=WATER_DEPT_ID,
        source_department_id="WATER",
        scope_mode="department_all",
        allowed_jurisdiction_ids=(),
        employee_status="active",
        granted_tools={"knowledge.retrieve": "deny"},
        tool_scope_patterns={},
    )
    assert (
        executor.execute_gated_call(
            denied_ctx, "knowledge.retrieve", {"query": "water pipe burst", "top_k": 3}
        ).allowed
        is False
    )

    # Employee proposes incident link -> officer approves -> unlinks -> individual SLAs preserved!
    prop_out = executor.execute_gated_call(
        granted_ctx,
        "incident.propose_link",
        {
            "source_grievance_id": str(g_marathi_portal),
            "target_grievance_id": str(g_english_email),
            "similarity_score": sug["similarity_score"],
            "explanation": "Matched Station Road water main rupture across portal and email.",
        },
    )
    assert prop_out.allowed is True
    link_id = prop_out.result_payload["id"]
    assert prop_out.result_payload["link_status"] == "PROPOSED"

    actor["uid"] = WATER_OFFICER_ID
    approved = client.post(
        f"/api/v1/officer/ai/incidents/links/{link_id}/decide",
        json={"decision": "approve", "note": "Verified same rupture site"},
    ).json()
    assert approved["link_status"] == "LINKED"
    # Individual grievance records and SLA deadlines preserved untouched!
    assert i_repo.grievances[g_marathi_portal].sla_due_at == sla_1
    assert i_repo.grievances[g_english_email].sla_due_at == sla_2
    assert i_repo.grievances[g_marathi_portal].tracking_ref == "LS-2026-WTR101"
    assert i_repo.grievances[g_english_email].tracking_ref == "LS-2026-WTR102"

    unlinked = client.post(
        f"/api/v1/officer/ai/incidents/links/{link_id}/decide",
        json={"decision": "unlink", "note": "Field team found separate branch lines"},
    ).json()
    assert unlinked["link_status"] == "UNLINKED"

    # Embedding provider outage on incident search reports provider_unavailable cleanly
    embedder.fail_next = True
    i_repo.grievances.pop(g_marathi_portal)  # force re-embed attempt
    i_repo.grievances[g_marathi_portal] = ServerIncidentCandidate(
        grievance_id=g_marathi_portal,
        tracking_ref="LS-2026-WTR101",
        citizen_user_id=uuid4(),
        department_id=WATER_DEPT_ID,
        category_id="CAT-WATER-01",
        status="SUBMITTED",
        priority="HIGH",
        title="New burst report",
        description="Water gushing out.",
        created_at=now,
    )
    outage_res = client.post(
        "/api/v1/officer/ai/incidents/detect",
        json={"grievance_ref_or_id": "LS-2026-WTR101", "limit": 5},
    ).json()
    assert outage_res["semantic_mode"] == "provider_unavailable"
    assert outage_res["degraded_reason"] == "MODEL_UNAVAILABLE"


def test_cnn_labeled_evaluation_harness_reports_honest_gating() -> None:
    report = evaluate_cnn_image_similarity(production_enabled=False)
    assert report.production_enabled is False
    assert report.total_pairs == 4
    assert 0.0 <= report.precision <= 1.0
    assert 0.0 <= report.recall <= 1.0
    assert 0.0 <= report.f1_score <= 1.0
    assert "DEFERRED_FOR_PRETRAINED_BACKBONE" in report.decision
