"""PostgreSQL repository and Protocol for Department Knowledge Sources & Vector Chunks."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from fastapi import HTTPException, status

from app.core.config import Settings, get_settings
from app.core.database import open_backend_service_transaction, open_rls_transaction
from app.features.ai_case.guardrails import redact_secrets
from app.features.department_ai.knowledge_and_incident_schemas import (
    DepartmentKnowledgeSourceRecord,
    KnowledgeChunkRecord,
    KnowledgeIngestionStatus,
)


class KnowledgeRepository(Protocol):
    """Abstraction enforcing platform-admin writes, version checks, & pre-filtered staff reads."""

    def list_sources_for_admin(
        self, actor_user_id: UUID, *, department_id: UUID | None = None
    ) -> list[DepartmentKnowledgeSourceRecord]: ...

    def get_source_for_admin(
        self, actor_user_id: UUID, source_id: UUID
    ) -> DepartmentKnowledgeSourceRecord: ...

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
    ) -> DepartmentKnowledgeSourceRecord: ...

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
    ) -> DepartmentKnowledgeSourceRecord: ...

    def revoke_source(
        self, actor_user_id: UUID, source_id: UUID
    ) -> DepartmentKnowledgeSourceRecord: ...

    def delete_source(
        self, actor_user_id: UUID, source_id: UUID
    ) -> DepartmentKnowledgeSourceRecord: ...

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
    ) -> DepartmentKnowledgeSourceRecord: ...

    def mark_mismatched_sources_stale(
        self,
        *,
        department_id: UUID | None,
        active_model: str,
        active_version: str,
        active_dimensions: int,
    ) -> int: ...

    def list_permitted_indexed_chunks_for_staff(
        self,
        actor_user_id: UUID,
        *,
        target_department_id: UUID,
        allowed_jurisdiction_ids: tuple[UUID, ...] | None = None,
        scope_mode: str = "department_all",
    ) -> tuple[list[DepartmentKnowledgeSourceRecord], list[KnowledgeChunkRecord]]: ...

    def list_permitted_sources_for_staff(
        self, actor_user_id: UUID, *, department_id: UUID
    ) -> list[DepartmentKnowledgeSourceRecord]: ...


class PostgresKnowledgeRepository:
    """PostgreSQL knowledge repository with strict RLS and atomic version checks."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    _SOURCE_SELECT = """
        SELECT s.id, s.department_id, d.source_department_id, d.department_name, s.jurisdiction_id,
            j.name,
               s.source_key, s.title, s.source_type, s.content_body, s.content_sha256,
               s.version, s.effective_from, s.effective_to, s.retention_until,
               s.access_classification, s.cross_department_readable, s.ingestion_status,
               s.embedding_model, s.embedding_version, s.embedding_dimensions,
               (
                   SELECT count(*) FROM app.department_knowledge_chunks c WHERE c.source_id = s.id
               ) AS chunk_count,
               s.is_active, s.revoked_at, s.deleted_at, s.last_indexed_at,
               s.last_error_code, s.last_error_detail, s.created_at, s.updated_at
        FROM app.department_knowledge_sources s
        JOIN app.departments d ON d.id = s.department_id
        LEFT JOIN app.jurisdictions j ON j.id = s.jurisdiction_id
    """

    _SOURCE_METADATA_SELECT = """
        SELECT s.id, s.department_id, d.source_department_id, d.department_name, s.jurisdiction_id,
            j.name,
               s.source_key, s.title, s.source_type, ''::text AS content_body, s.content_sha256,
               s.version, s.effective_from, s.effective_to, s.retention_until,
               s.access_classification, s.cross_department_readable, s.ingestion_status,
               s.embedding_model, s.embedding_version, s.embedding_dimensions,
               0::bigint AS chunk_count,
               s.is_active, s.revoked_at, s.deleted_at, s.last_indexed_at,
               s.last_error_code, s.last_error_detail, s.created_at, s.updated_at
        FROM app.department_knowledge_sources s
        JOIN app.departments d ON d.id = s.department_id
        LEFT JOIN app.jurisdictions j ON j.id = s.jurisdiction_id
    """

    def _row_to_source(self, r: tuple[Any, ...]) -> DepartmentKnowledgeSourceRecord:
        return DepartmentKnowledgeSourceRecord(
            id=r[0],
            department_id=r[1],
            department_code=r[2],
            department_name=r[3],
            jurisdiction_id=r[4],
            jurisdiction_name=r[5],
            source_key=r[6],
            title=r[7],
            source_type=r[8],
            content_body=r[9],
            content_sha256=r[10],
            version=int(r[11]),
            effective_from=r[12],
            effective_to=r[13],
            retention_until=r[14],
            access_classification=r[15],
            cross_department_readable=bool(r[16]),
            ingestion_status=r[17],
            embedding_model=r[18],
            embedding_version=r[19],
            embedding_dimensions=int(r[20]) if r[20] is not None else None,
            chunk_count=int(r[21] or 0),
            is_active=bool(r[22]),
            revoked_at=r[23],
            deleted_at=r[24],
            last_indexed_at=r[25],
            last_error_code=r[26],
            last_error_detail=r[27],
            created_at=r[28],
            updated_at=r[29],
        )

    def _require_admin(self, conn: Any, actor_user_id: UUID) -> None:
        row = conn.execute("SELECT app.is_platform_admin(%s)", (str(actor_user_id),)).fetchone()
        if not row or not bool(row[0]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Platform admin privilege required for knowledge management.",
            )

    def list_sources_for_admin(
        self, actor_user_id: UUID, *, department_id: UUID | None = None
    ) -> list[DepartmentKnowledgeSourceRecord]:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            self._require_admin(conn, actor_user_id)
            where = "WHERE s.deleted_at IS NULL"
            params: list[Any] = []
            if department_id is not None:
                where += " AND s.department_id = %s"
                params.append(str(department_id))
            rows = conn.execute(
                self._SOURCE_SELECT + f" {where} ORDER BY s.updated_at DESC",
                tuple(params),
            ).fetchall()
            return [self._row_to_source(r) for r in rows]

    def get_source_for_admin(
        self, actor_user_id: UUID, source_id: UUID
    ) -> DepartmentKnowledgeSourceRecord:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            self._require_admin(conn, actor_user_id)
            row = conn.execute(
                self._SOURCE_SELECT + " WHERE s.id = %s LIMIT 1",
                (str(source_id),),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Knowledge source not found.")
            return self._row_to_source(row)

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
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            self._require_admin(conn, actor_user_id)

        with open_backend_service_transaction(self._settings) as conn:
            ins = conn.execute(
                """
                INSERT INTO app.department_knowledge_sources (
                    department_id, jurisdiction_id, source_key, title, source_type,
                    content_body, content_sha256, effective_from, effective_to,
                    retention_until, access_classification, cross_department_readable,
                    ingestion_status, created_by_user_id, updated_by_user_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending', %s, %s)
                RETURNING id
                """,
                (
                    str(department_id),
                    str(jurisdiction_id) if jurisdiction_id else None,
                    source_key,
                    title,
                    source_type,
                    content_body,
                    content_sha256,
                    effective_from,
                    effective_to,
                    retention_until,
                    access_classification,
                    cross_department_readable,
                    str(actor_user_id),
                    str(actor_user_id),
                ),
            ).fetchone()
            assert ins is not None
            row = conn.execute(self._SOURCE_SELECT + " WHERE s.id = %s", (str(ins[0]),)).fetchone()
            assert row is not None
            return self._row_to_source(row)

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
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            self._require_admin(conn, actor_user_id)

        with open_backend_service_transaction(self._settings) as conn:
            cur = conn.execute(
                "SELECT version, deleted_at FROM app.department_knowledge_sources WHERE id = %s "
                "FOR UPDATE",
                (str(source_id),),
            ).fetchone()
            if not cur or cur[1] is not None:
                raise HTTPException(
                    status_code=404, detail="Knowledge source not found or deleted."
                )
            if int(cur[0]) != expected_version:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Knowledge source version conflict: expected {expected_version}, current "
                        f"{cur[0]}."
                    ),
                )

            conn.execute(
                """
                UPDATE app.department_knowledge_sources
                SET title = COALESCE(%s, title),
                    source_type = COALESCE(%s, source_type),
                    jurisdiction_id = CASE WHEN %s THEN NULL ELSE COALESCE(%s, jurisdiction_id) END,
                    content_body = COALESCE(%s, content_body),
                    content_sha256 = COALESCE(%s, content_sha256),
                    effective_from = COALESCE(%s, effective_from),
                    effective_to = COALESCE(%s, effective_to),
                    retention_until = COALESCE(%s, retention_until),
                    access_classification = COALESCE(%s, access_classification),
                    cross_department_readable = COALESCE(%s, cross_department_readable),
                    version = version + 1,
                    ingestion_status = (
                        CASE WHEN %s IS NOT NULL THEN 'stale' ELSE ingestion_status END
                    ),
                    updated_by_user_id = %s,
                    updated_at = now()
                WHERE id = %s
                """,
                (
                    title,
                    source_type,
                    clear_jurisdiction,
                    str(jurisdiction_id) if jurisdiction_id else None,
                    content_body,
                    content_sha256,
                    effective_from,
                    effective_to,
                    retention_until,
                    access_classification,
                    cross_department_readable,
                    content_body,
                    str(actor_user_id),
                    str(source_id),
                ),
            )
            row = conn.execute(
                self._SOURCE_SELECT + " WHERE s.id = %s", (str(source_id),)
            ).fetchone()
            assert row is not None
            return self._row_to_source(row)

    def revoke_source(
        self, actor_user_id: UUID, source_id: UUID
    ) -> DepartmentKnowledgeSourceRecord:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            self._require_admin(conn, actor_user_id)
        with open_backend_service_transaction(self._settings) as conn:
            conn.execute(
                "DELETE FROM app.department_knowledge_chunks WHERE source_id = %s",
                (str(source_id),),
            )
            conn.execute(
                """
                UPDATE app.department_knowledge_sources
                SET is_active = false,
                    revoked_at = now(),
                    ingestion_status = 'revoked',
                    version = version + 1,
                    updated_by_user_id = %s,
                    updated_at = now()
                WHERE id = %s
                """,
                (str(actor_user_id), str(source_id)),
            )
            row = conn.execute(
                self._SOURCE_SELECT + " WHERE s.id = %s", (str(source_id),)
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Knowledge source not found.")
            return self._row_to_source(row)

    def delete_source(
        self, actor_user_id: UUID, source_id: UUID
    ) -> DepartmentKnowledgeSourceRecord:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            self._require_admin(conn, actor_user_id)
        with open_backend_service_transaction(self._settings) as conn:
            conn.execute(
                "DELETE FROM app.department_knowledge_chunks WHERE source_id = %s",
                (str(source_id),),
            )
            conn.execute(
                """
                UPDATE app.department_knowledge_sources
                SET is_active = false,
                    deleted_at = now(),
                    ingestion_status = 'deleted',
                    version = version + 1,
                    updated_by_user_id = %s,
                    updated_at = now()
                WHERE id = %s
                """,
                (str(actor_user_id), str(source_id)),
            )
            row = conn.execute(
                self._SOURCE_SELECT + " WHERE s.id = %s", (str(source_id),)
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Knowledge source not found.")
            return self._row_to_source(row)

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
        with open_backend_service_transaction(self._settings) as conn:
            src = conn.execute(
                """
                SELECT department_id, jurisdiction_id, is_active, deleted_at, revoked_at,
                       version, content_sha256
                FROM app.department_knowledge_sources
                WHERE id = %s
                FOR UPDATE
                """,
                (str(source_id),),
            ).fetchone()
            if not src:
                raise HTTPException(status_code=404, detail="Knowledge source not found.")
            dept_id, jur_id, is_active, deleted_at, revoked_at, cur_ver, cur_sha = src
            if expected_version is not None and int(cur_ver) != expected_version:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Knowledge source changed concurrently during indexing "
                        f"(expected v{expected_version}, found v{cur_ver})."
                    ),
                )
            if expected_content_sha256 is not None and str(cur_sha) != expected_content_sha256:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Knowledge source content changed concurrently during indexing.",
                )
            conn.execute(
                "DELETE FROM app.department_knowledge_chunks WHERE source_id = %s",
                (str(source_id),),
            )
            if (
                is_active
                and deleted_at is None
                and revoked_at is None
                and ingestion_status == "indexed"
            ):
                for ch in chunks:
                    vec = ch.get("embedding_values")
                    vec_literal = "[" + ",".join(str(float(x)) for x in vec) + "]" if vec else None
                    conn.execute(
                        """
                        INSERT INTO app.department_knowledge_chunks (
                            source_id, department_id, jurisdiction_id, chunk_index,
                            chunk_text, content_sha256, embedding_model, embedding_version,
                            embedding_dimensions, embedding_values, embedding_vec
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::extensions.vector)
                        """,
                        (
                            str(source_id),
                            str(dept_id),
                            str(jur_id) if jur_id else None,
                            int(ch["chunk_index"]),
                            ch["chunk_text"],
                            ch["content_sha256"],
                            embedding_model,
                            embedding_version,
                            embedding_dimensions,
                            vec,
                            vec_literal,
                        ),
                    )
            conn.execute(
                """
                UPDATE app.department_knowledge_sources
                SET ingestion_status = (
                    CASE WHEN is_active = false THEN ingestion_status ELSE %s END
                ),
                    embedding_model = %s,
                    embedding_version = %s,
                    embedding_dimensions = %s,
                    last_indexed_at = CASE WHEN %s = 'indexed' THEN now() ELSE last_indexed_at END,
                    last_error_code = %s,
                    last_error_detail = %s,
                    updated_at = now()
                WHERE id = %s
                """,
                (
                    ingestion_status,
                    embedding_model,
                    embedding_version,
                    embedding_dimensions,
                    ingestion_status,
                    error_code,
                    redact_secrets(error_detail or "")[:400] if error_detail else None,
                    str(source_id),
                ),
            )
            row = conn.execute(
                self._SOURCE_SELECT + " WHERE s.id = %s", (str(source_id),)
            ).fetchone()
            assert row is not None
            return self._row_to_source(row)

    def mark_mismatched_sources_stale(
        self,
        *,
        department_id: UUID | None,
        active_model: str,
        active_version: str,
        active_dimensions: int,
    ) -> int:
        with open_backend_service_transaction(self._settings) as conn:
            res = conn.execute(
                """
                UPDATE app.department_knowledge_sources
                SET ingestion_status = 'stale', updated_at = now()
                WHERE is_active = true AND deleted_at IS NULL AND revoked_at IS NULL
                  AND ingestion_status = 'indexed'
                  AND (%s::uuid IS NULL OR department_id = %s::uuid)
                  AND (
                      embedding_model IS DISTINCT FROM %s
                      OR embedding_version IS DISTINCT FROM %s
                      OR embedding_dimensions IS DISTINCT FROM %s
                  )
                """,
                (
                    str(department_id) if department_id else None,
                    str(department_id) if department_id else None,
                    active_model,
                    active_version,
                    active_dimensions,
                ),
            )
            return int(res.rowcount or 0)

    def list_permitted_indexed_sources_for_staff(
        self,
        actor_user_id: UUID,
        *,
        target_department_id: UUID,
        allowed_jurisdiction_ids: tuple[UUID, ...] | None = None,
        scope_mode: str = "department_all",
    ) -> list[DepartmentKnowledgeSourceRecord]:
        now_ts = datetime.now(UTC)
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            rows = conn.execute(
                self._SOURCE_METADATA_SELECT
                + """
                WHERE s.is_active = true
                  AND s.deleted_at IS NULL
                  AND s.revoked_at IS NULL
                  AND s.ingestion_status = 'indexed'
                  AND (s.effective_from IS NULL OR s.effective_from <= %s)
                  AND (s.effective_to IS NULL OR s.effective_to >= %s)
                  AND (s.retention_until IS NULL OR s.retention_until > %s)
                  AND (
                      s.department_id = %s
                      OR s.cross_department_readable = true
                      OR s.access_classification = 'public_policy'
                  )
                """,
                (now_ts, now_ts, now_ts, str(target_department_id)),
            ).fetchall()
            sources = [self._row_to_source(r) for r in rows]
            if scope_mode == "selected_jurisdictions" and allowed_jurisdiction_ids is not None:
                allowed_set = set(allowed_jurisdiction_ids)
                sources = [
                    s
                    for s in sources
                    if s.jurisdiction_id is None or s.jurisdiction_id in allowed_set
                ]
            return sources

    def list_permitted_indexed_chunks_for_staff(
        self,
        actor_user_id: UUID,
        *,
        target_department_id: UUID,
        allowed_jurisdiction_ids: tuple[UUID, ...] | None = None,
        scope_mode: str = "department_all",
    ) -> tuple[list[DepartmentKnowledgeSourceRecord], list[KnowledgeChunkRecord]]:
        now_ts = datetime.now(UTC)
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            rows = conn.execute(
                self._SOURCE_METADATA_SELECT
                + """
                WHERE s.is_active = true
                  AND s.deleted_at IS NULL
                  AND s.revoked_at IS NULL
                  AND s.ingestion_status = 'indexed'
                  AND (s.effective_from IS NULL OR s.effective_from <= %s)
                  AND (s.effective_to IS NULL OR s.effective_to >= %s)
                  AND (s.retention_until IS NULL OR s.retention_until > %s)
                  AND (
                      s.department_id = %s
                      OR s.cross_department_readable = true
                      OR s.access_classification = 'public_policy'
                  )
                """,
                (now_ts, now_ts, now_ts, str(target_department_id)),
            ).fetchall()
            sources = [self._row_to_source(r) for r in rows]
            if scope_mode == "selected_jurisdictions" and allowed_jurisdiction_ids is not None:
                allowed_set = set(allowed_jurisdiction_ids)
                sources = [
                    s
                    for s in sources
                    if s.jurisdiction_id is None or s.jurisdiction_id in allowed_set
                ]
            src_ids = [str(s.id) for s in sources]
            if not src_ids:
                return [], []
            chunk_rows = conn.execute(
                """
                SELECT id, source_id, department_id, jurisdiction_id, chunk_index,
                       chunk_text, content_sha256, embedding_model, embedding_version,
                       embedding_dimensions, embedding_values
                FROM app.department_knowledge_chunks
                WHERE source_id = ANY(%s::uuid[])
                ORDER BY source_id, chunk_index ASC
                """,
                (src_ids,),
            ).fetchall()
            chunks = [
                KnowledgeChunkRecord(
                    id=c[0],
                    source_id=c[1],
                    department_id=c[2],
                    jurisdiction_id=c[3],
                    chunk_index=int(c[4]),
                    chunk_text=c[5],
                    content_sha256=c[6],
                    embedding_model=c[7],
                    embedding_version=c[8],
                    embedding_dimensions=int(c[9]) if c[9] is not None else None,
                    embedding_values=list(c[10]) if c[10] is not None else None,
                )
                for c in chunk_rows
            ]
            return sources, chunks

    def list_permitted_sources_for_staff(
        self, actor_user_id: UUID, *, department_id: UUID
    ) -> list[DepartmentKnowledgeSourceRecord]:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            rows = conn.execute(
                self._SOURCE_SELECT
                + """
                WHERE s.deleted_at IS NULL
                  AND (
                      s.department_id = %s
                      OR s.cross_department_readable = true
                      OR s.access_classification = 'public_policy'
                  )
                ORDER BY s.updated_at DESC
                """,
                (str(department_id),),
            ).fetchall()
            return [self._row_to_source(r) for r in rows]
