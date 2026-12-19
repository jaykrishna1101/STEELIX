"""PostgreSQL repository and Protocol for server-side incident candidates & link review."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import UTC, datetime
from typing import Any, Literal, Protocol
from uuid import UUID

from fastapi import HTTPException, status

from app.core.config import Settings, get_settings
from app.core.database import open_backend_service_transaction, open_rls_transaction
from app.features.ai_case.guardrails import redact_secrets
from app.features.department_ai.embedding_client import EmbeddingVector
from app.features.department_ai.knowledge_and_incident_schemas import (
    IncidentLinkRecordView,
    IncidentLinkStatus,
    ServerIncidentCandidate,
)


class IncidentMatchingRepository(Protocol):
    """Repository loading authorized server-side candidates and managing incident links."""

    def load_source_and_candidates(
        self,
        actor_user_id: UUID,
        *,
        ref_or_id: str,
        limit: int = 40,
        pinned_department_id: UUID | None = None,
        allowed_jurisdiction_ids: tuple[UUID, ...] | None = None,
        scope_mode: str = "department_all",
    ) -> tuple[ServerIncidentCandidate, list[ServerIncidentCandidate]]: ...

    def upsert_grievance_embedding(
        self, candidate: ServerIncidentCandidate, vec: EmbeddingVector
    ) -> None: ...

    def list_incident_links(
        self,
        actor_user_id: UUID,
        *,
        grievance_id: UUID | None = None,
        department_id: UUID | None = None,
    ) -> list[IncidentLinkRecordView]: ...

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
    ) -> IncidentLinkRecordView: ...

    def decide_incident_link(
        self,
        actor_user_id: UUID,
        link_id: UUID,
        *,
        decision: Literal["approve", "reject", "unlink"],
        note: str,
    ) -> IncidentLinkRecordView: ...


class PostgresIncidentRepository:
    """PostgreSQL implementation preserving RLS and individual grievance SLAs/records."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def _require_staff(
        self, conn: Any, actor_user_id: UUID, department_id: UUID | None = None
    ) -> None:
        row = conn.execute("SELECT app.is_platform_admin(%s)", (str(actor_user_id),)).fetchone()
        if row and bool(row[0]):
            return
        if department_id is not None:
            sa = conn.execute(
                """
                SELECT 1 FROM app.staff_assignments
                WHERE user_id = %s AND is_active = true
                  AND role IN ('officer', 'supervisor', 'admin')
                  AND department_id = %s
                LIMIT 1
                """,
                (str(actor_user_id), str(department_id)),
            ).fetchone()
        else:
            sa = conn.execute(
                """
                SELECT 1 FROM app.staff_assignments
                WHERE user_id = %s AND is_active = true
                  AND role IN ('officer', 'supervisor', 'admin')
                LIMIT 1
                """,
                (str(actor_user_id),),
            ).fetchone()
        if not sa:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Authorized department staff assignment is required.",
            )

    @staticmethod
    def _row_to_candidate(r: tuple[Any, ...]) -> ServerIncidentCandidate:
        return ServerIncidentCandidate(
            grievance_id=r[0],
            tracking_ref=r[1],
            citizen_user_id=r[2],
            department_id=r[3],
            jurisdiction_id=r[4],
            jurisdiction_name=r[5],
            category_id=r[6],
            status=r[7],
            priority=r[8],
            title=r[9],
            description=r[10] or r[9],
            broad_locality=r[11],
            latitude=float(r[12]) if r[12] is not None else None,
            longitude=float(r[13]) if r[13] is not None else None,
            is_sensitive=bool(r[14]),
            sla_due_at=r[15],
            created_at=r[16],
            existing_text_embedding=list(r[17]) if r[17] is not None else None,
            existing_embedding_model=r[18],
            existing_embedding_version=r[19],
            existing_embedding_dimensions=int(r[20]) if r[20] is not None else None,
            postgis_distance_meters=(float(r[21]) if len(r) > 21 and r[21] is not None else None),
        )

    _CAND_SELECT_COLUMNS = """
        SELECT g.id, g.tracking_ref, g.citizen_user_id, g.department_id,
               g.jurisdiction_id, j.name, g.category_id, g.status, g.priority,
               g.title, COALESCE(gpd.raw_complaint_text, g.public_summary), g.broad_locality,
               extensions.ST_Y(gl.exact_point::extensions.geometry),
               extensions.ST_X(gl.exact_point::extensions.geometry),
               g.is_sensitive, g.sla_due_at, g.created_at,
               sf.text_embedding, sf.embedding_model, sf.embedding_version, sf.embedding_dimensions
    """

    _CAND_FROM = """
        FROM app.grievances g
        LEFT JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
        LEFT JOIN app.grievance_private_details gpd ON gpd.grievance_id = g.id
        LEFT JOIN app.grievance_locations gl ON gl.grievance_id = g.id
        LEFT JOIN app.grievance_similarity_features sf ON sf.grievance_id = g.id
    """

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
        try:
            g_uuid = UUID(cleaned)
            where_ref = "g.id = %s"
            ref_param: Any = str(g_uuid)
        except ValueError:
            where_ref = "UPPER(g.tracking_ref) = UPPER(%s)"
            ref_param = cleaned

        with open_rls_transaction(actor_user_id, self._settings) as conn:
            src_row = conn.execute(
                self._CAND_SELECT_COLUMNS
                + ", NULL::double precision"
                + self._CAND_FROM
                + f" WHERE {where_ref} LIMIT 1",
                (ref_param,),
            ).fetchone()
            if not src_row:
                raise HTTPException(
                    status_code=404,
                    detail="Source grievance not found within authorized scope.",
                )
            src = self._row_to_candidate(src_row)
            self._require_staff(conn, actor_user_id, src.department_id)
            if pinned_department_id is not None and src.department_id != pinned_department_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        "Source grievance belongs to another department outside pinned employee "
                        "scope."
                    ),
                )
            jur_filter = ""
            params: list[Any] = [str(src.grievance_id), str(src.department_id)]
            if scope_mode == "selected_jurisdictions":
                allowed_list = [str(j) for j in (allowed_jurisdiction_ids or ())]
                if src.jurisdiction_id is None or str(src.jurisdiction_id) not in allowed_list:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=(
                            "Source grievance is outside the AI employee's pinned jurisdiction "
                            "scope."
                        ),
                    )
                jur_filter = " AND g.jurisdiction_id = ANY(%s::uuid[])"
                params.append(allowed_list)
            params.append(limit)

            cand_rows = conn.execute(
                self._CAND_SELECT_COLUMNS
                + """
                , CASE
                    WHEN gl.exact_point IS NOT NULL AND src_gl.exact_point IS NOT NULL
                        THEN extensions.ST_Distance(gl.exact_point, src_gl.exact_point)
                    ELSE NULL
                END AS postgis_distance_meters
                """
                + self._CAND_FROM
                + """
                LEFT JOIN app.grievance_locations src_gl ON src_gl.grievance_id = %s
                """
                + f"""
                WHERE g.id <> %s
                  AND g.department_id = %s
                  {jur_filter}
                ORDER BY
                    CASE
                        WHEN gl.exact_point IS NOT NULL
                             AND src_gl.exact_point IS NOT NULL
                             AND extensions.ST_DWithin(gl.exact_point, src_gl.exact_point, 500.0)
                            THEN 0
                        ELSE 1
                    END ASC,
                    g.created_at DESC
                LIMIT %s
                """,
                (str(src.grievance_id), *params),
            ).fetchall()
            candidates = [self._row_to_candidate(r) for r in cand_rows]
            return src, candidates

    def upsert_grievance_embedding(
        self, candidate: ServerIncidentCandidate, vec: EmbeddingVector
    ) -> None:
        text_hash = hashlib.sha256(
            f"{candidate.title}\n{candidate.description}".encode()
        ).hexdigest()
        with open_backend_service_transaction(self._settings) as conn:
            conn.execute(
                """
                INSERT INTO app.grievance_similarity_features (
                    grievance_id, department_id, jurisdiction_id, text_sha256,
                    embedding_model, embedding_version, embedding_dimensions, text_embedding
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (grievance_id) DO UPDATE
                SET text_sha256 = EXCLUDED.text_sha256,
                    embedding_model = EXCLUDED.embedding_model,
                    embedding_version = EXCLUDED.embedding_version,
                    embedding_dimensions = EXCLUDED.embedding_dimensions,
                    text_embedding = EXCLUDED.text_embedding,
                    indexed_at = now(),
                    updated_at = now()
                """,
                (
                    str(candidate.grievance_id),
                    str(candidate.department_id),
                    str(candidate.jurisdiction_id) if candidate.jurisdiction_id else None,
                    text_hash,
                    vec.model_name,
                    vec.model_version,
                    vec.dimensions,
                    vec.values,
                ),
            )

    _LINK_SELECT = """
        SELECT l.id, l.incident_id, inc.incident_ref, inc.title, inc.status,
               inc.department_id, l.grievance_id, g.tracking_ref, g.status, g.sla_due_at,
               l.source_grievance_id, l.link_status, l.similarity_score, l.match_type,
               l.explanation, l.signal_summary, l.reviewed_by_user_id, l.reviewed_at,
               l.created_at, l.updated_at
        FROM app.incident_grievance_links l
        JOIN app.incidents inc ON inc.id = l.incident_id
        JOIN app.grievances g ON g.id = l.grievance_id
    """

    @staticmethod
    def _row_to_link(r: tuple[Any, ...]) -> IncidentLinkRecordView:
        return IncidentLinkRecordView(
            id=r[0],
            incident_id=r[1],
            incident_ref=r[2],
            incident_title=r[3],
            incident_status=r[4],
            department_id=r[5],
            grievance_id=r[6],
            tracking_ref=r[7],
            grievance_status=r[8],
            grievance_sla_due_at=r[9],
            source_grievance_id=r[10],
            link_status=r[11],
            similarity_score=float(r[12]) if r[12] is not None else None,
            match_type=r[13],
            explanation=r[14],
            signal_summary=dict(r[15] or {}),
            reviewed_by_user_id=r[16],
            reviewed_at=r[17],
            created_at=r[18],
            updated_at=r[19],
        )

    def list_incident_links(
        self,
        actor_user_id: UUID,
        *,
        grievance_id: UUID | None = None,
        department_id: UUID | None = None,
    ) -> list[IncidentLinkRecordView]:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            self._require_staff(conn, actor_user_id, department_id)
            clauses: list[str] = []
            params: list[Any] = []
            if grievance_id is not None:
                clauses.append("(l.grievance_id = %s OR l.source_grievance_id = %s)")
                params.extend([str(grievance_id), str(grievance_id)])
            if department_id is not None:
                clauses.append("inc.department_id = %s")
                params.append(str(department_id))
            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            rows = conn.execute(
                self._LINK_SELECT + f" {where} ORDER BY l.updated_at DESC LIMIT 60",
                tuple(params),
            ).fetchall()
            return [self._row_to_link(r) for r in rows]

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
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            src_row = conn.execute(
                "SELECT department_id, jurisdiction_id, title, priority FROM app.grievances WHERE "
                "id = %s",
                (str(source_grievance_id),),
            ).fetchone()
            tgt_row = conn.execute(
                "SELECT department_id, jurisdiction_id FROM app.grievances WHERE id = %s",
                (str(target_grievance_id),),
            ).fetchone()
            if not src_row or not tgt_row:
                raise HTTPException(status_code=404, detail="Source or target grievance not found.")
            dept_id = src_row[0]
            self._require_staff(conn, actor_user_id, dept_id)
            if pinned_department_id is not None and dept_id != pinned_department_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Incident linking denied outside pinned AI employee department scope.",
                )
            if tgt_row[0] != dept_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        "Cross-department incident linking requires explicit supervisor "
                        "coordination."
                    ),
                )
            if scope_mode == "selected_jurisdictions":
                allowed_jurs = set(allowed_jurisdiction_ids or ())
                if src_row[1] not in allowed_jurs or tgt_row[1] not in allowed_jurs:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=(
                            "Incident linking denied outside pinned AI employee jurisdiction scope."
                        ),
                    )

        with open_backend_service_transaction(self._settings) as conn:
            resolved_inc_id = incident_id
            if resolved_inc_id is None:
                existing_inc = conn.execute(
                    "SELECT incident_id FROM app.incident_grievance_links WHERE grievance_id = %s "
                    "AND link_status IN ('LINKED', 'PROPOSED') LIMIT 1",
                    (str(source_grievance_id),),
                ).fetchone()
                if existing_inc:
                    resolved_inc_id = existing_inc[0]
            if resolved_inc_id is None:
                inc_ref = f"INC-{datetime.now(UTC).year}-{secrets.token_hex(3).upper()}"
                ins_inc = conn.execute(
                    """
                    INSERT INTO app.incidents (
                        incident_ref, title, department_id, jurisdiction_id, status, severity,
                        created_by_user_id
                    )
                    VALUES (%s, %s, %s, %s, 'OPEN', %s, %s)
                    RETURNING id
                    """,
                    (
                        inc_ref,
                        (incident_title or src_row[2] or "Clustered Incident")[:200],
                        str(dept_id),
                        str(src_row[1]) if src_row[1] else None,
                        src_row[3]
                        if src_row[3] in {"CRITICAL", "HIGH", "MEDIUM", "LOW"}
                        else "MEDIUM",
                        str(actor_user_id),
                    ),
                ).fetchone()
                assert ins_inc is not None
                resolved_inc_id = ins_inc[0]
                conn.execute(
                    """
                    INSERT INTO app.incident_grievance_links (
                        incident_id, grievance_id, link_status, signal_summary, created_by_user_id
                    )
                    VALUES (%s, %s, 'LINKED', '{"role": "anchor_case"}'::jsonb, %s)
                    ON CONFLICT (incident_id, grievance_id) DO NOTHING
                    """,
                    (str(resolved_inc_id), str(source_grievance_id), str(actor_user_id)),
                )

            link_ins = conn.execute(
                """
                INSERT INTO app.incident_grievance_links (
                    incident_id, grievance_id, source_grievance_id, link_status,
                    similarity_score, match_type, explanation, signal_summary,
                    model_provider, model_name, created_by_user_id
                )
                VALUES (%s, %s, %s, 'PROPOSED', %s, %s, %s, %s::jsonb, %s, %s, %s)
                ON CONFLICT (incident_id, grievance_id) DO UPDATE
                SET link_status = 'PROPOSED',
                    source_grievance_id = EXCLUDED.source_grievance_id,
                    similarity_score = EXCLUDED.similarity_score,
                    match_type = EXCLUDED.match_type,
                    explanation = EXCLUDED.explanation,
                    signal_summary = EXCLUDED.signal_summary,
                    updated_at = now()
                RETURNING id
                """,
                (
                    str(resolved_inc_id),
                    str(target_grievance_id),
                    str(source_grievance_id),
                    similarity_score,
                    match_type,
                    redact_secrets(explanation)[:500],
                    json.dumps(signal_summary, default=str),
                    model_provider,
                    model_name,
                    str(actor_user_id),
                ),
            ).fetchone()
            assert link_ins is not None
            row = conn.execute(
                self._LINK_SELECT + " WHERE l.id = %s", (str(link_ins[0]),)
            ).fetchone()
            assert row is not None
            return self._row_to_link(row)

    def decide_incident_link(
        self,
        actor_user_id: UUID,
        link_id: UUID,
        *,
        decision: Literal["approve", "reject", "unlink"],
        note: str,
    ) -> IncidentLinkRecordView:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            row_meta = conn.execute(
                """
                SELECT inc.department_id, l.grievance_id, l.link_status
                FROM app.incident_grievance_links l
                JOIN app.incidents inc ON inc.id = l.incident_id
                WHERE l.id = %s
                """,
                (str(link_id),),
            ).fetchone()
            if not row_meta:
                raise HTTPException(status_code=404, detail="Incident link suggestion not found.")
            self._require_staff(conn, actor_user_id, row_meta[0])

        target_status: IncidentLinkStatus = {
            "approve": "LINKED",
            "reject": "REJECTED",
            "unlink": "UNLINKED",
        }[decision]

        with open_backend_service_transaction(self._settings) as conn:
            conn.execute(
                """
                UPDATE app.incident_grievance_links
                SET link_status = %s,
                    reviewed_by_user_id = %s,
                    reviewed_at = now(),
                    explanation = CASE
                        WHEN %s <> '' THEN %s
                        ELSE explanation
                    END,
                    updated_at = now()
                WHERE id = %s
                """,
                (
                    target_status,
                    str(actor_user_id),
                    note.strip(),
                    redact_secrets(note.strip())[:500],
                    str(link_id),
                ),
            )
            conn.execute(
                """
                SELECT app.append_audit_event(
                    %s::uuid, 'supervisor', %s, 'app.incident_grievance_links',
                    %s, 'INCIDENT_LINK_REVIEW_V1', 'SUCCEEDED', %s::jsonb
                )
                """,
                (
                    str(row_meta[1]),
                    f"incident_link.{decision}",
                    str(link_id),
                    json.dumps(
                        {"decision": decision, "new_status": target_status, "note": note[:200]}
                    ),
                ),
            )
            row = conn.execute(self._LINK_SELECT + " WHERE l.id = %s", (str(link_id),)).fetchone()
            assert row is not None
            return self._row_to_link(row)
