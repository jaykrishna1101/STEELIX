"""Department Knowledge RAG service with ACL pre-filtering, cache invalidation, and citations.

Ported concepts from OpenMausBot / Ylar (`server/memory-store.ts`, `memory-entries.ts`,
`memory-capture.ts`) under Apache License 2.0 (Copyright 2026 Milind Soni and contributors):
- Optimistic version conflict detection (`expected_version` -> HTTP 409).
- Secret redaction, retention & effective date enforcement, and revocation/deletion cleanup.
"""

from __future__ import annotations

import hashlib
import re
from collections import OrderedDict
from datetime import UTC, datetime
from threading import Lock
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings, get_settings
from app.features.ai_case.guardrails import redact_secrets
from app.features.ai_support.knowledge_ingestion import chunk_text
from app.features.department_ai.embedding_client import (
    EmbeddingTransport,
    HttpxEmbeddingTransport,
    cosine_similarity,
)
from app.features.department_ai.knowledge_and_incident_schemas import (
    DepartmentKnowledgeCreateInput,
    DepartmentKnowledgeSearchResult,
    DepartmentKnowledgeSourceRecord,
    DepartmentKnowledgeUpdateInput,
    KnowledgeCitation,
    ReindexKnowledgeResponse,
)
from app.features.department_ai.knowledge_repository import (
    KnowledgeRepository,
    PostgresKnowledgeRepository,
)
from app.features.department_ai.model_client import ModelRuntimeError

_SECRET_LEAK_RE = re.compile(
    r"(?:AIza[0-9A-Za-z\-_]{20,}|sk-[A-Za-z0-9]{20,}|"
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)",
    re.IGNORECASE,
)
_MIN_RELIABLE_SIMILARITY = 0.22
_MAX_CACHE_ENTRIES = 256
_SHARED_CACHE_LOCK = Lock()
_SHARED_QUERY_CACHE: OrderedDict[tuple[Any, ...], DepartmentKnowledgeSearchResult] = OrderedDict()


def clear_knowledge_query_cache_for_tests() -> None:
    """Clear process-wide RAG query cache (test isolation helper)."""
    with _SHARED_CACHE_LOCK:
        _SHARED_QUERY_CACHE.clear()


class DepartmentKnowledgeService:
    """Manages versioned department policies/SOPs and ACL-scoped semantic RAG retrieval."""

    def __init__(
        self,
        repo: KnowledgeRepository,
        embedder: EmbeddingTransport,
        settings: Settings | None = None,
    ) -> None:
        self._repo = repo
        self._embedder = embedder
        self._settings = settings or get_settings()
        self._cache_lock = _SHARED_CACHE_LOCK
        self._query_cache = _SHARED_QUERY_CACHE

    def _invalidate_cache(self, department_id: UUID | None = None) -> None:
        with self._cache_lock:
            if department_id is None:
                self._query_cache.clear()
                return
            keys_to_drop = [
                k
                for k in self._query_cache
                if k[0] == str(department_id)
                or (len(k) > 7 and any(s[0] == str(department_id) for s in k[7]))
            ]
            for k in keys_to_drop:
                self._query_cache.pop(k, None)

    @staticmethod
    def _validate_content_safety(content_body: str, access_classification: str) -> str:
        if _SECRET_LEAK_RE.search(content_body):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "Knowledge documents must not contain raw API keys, tokens, or private keys."
                ),
            )
        if access_classification == "public_policy" and re.search(
            r"\bLS-\d{4}-[A-F0-9]{6,}\b|\bcitizen_user_id\b", content_body, re.IGNORECASE
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "Citizen-private grievance records must not be mixed into public_policy "
                    "knowledge."
                ),
            )
        return redact_secrets(content_body).strip()

    @staticmethod
    def _content_hash(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def list_admin_sources(
        self, actor: AuthenticatedCitizen, *, department_id: UUID | None = None
    ) -> list[DepartmentKnowledgeSourceRecord]:
        return self._repo.list_sources_for_admin(actor.user_id, department_id=department_id)

    def list_staff_sources(
        self, actor: AuthenticatedCitizen, *, department_id: UUID
    ) -> list[DepartmentKnowledgeSourceRecord]:
        return self._repo.list_permitted_sources_for_staff(
            actor.user_id, department_id=department_id
        )

    def create_and_index_source(
        self, actor: AuthenticatedCitizen, payload: DepartmentKnowledgeCreateInput
    ) -> DepartmentKnowledgeSourceRecord:
        clean_content = self._validate_content_safety(
            payload.content_body, payload.access_classification
        )
        src = self._repo.create_source(
            actor.user_id,
            department_id=payload.department_id,
            jurisdiction_id=payload.jurisdiction_id,
            source_key=payload.source_key,
            title=payload.title.strip(),
            source_type=payload.source_type,
            content_body=clean_content,
            content_sha256=self._content_hash(clean_content),
            effective_from=payload.effective_from,
            effective_to=payload.effective_to,
            retention_until=payload.retention_until,
            access_classification=payload.access_classification,
            cross_department_readable=payload.cross_department_readable,
        )
        self._invalidate_cache(payload.department_id)
        return self._index_source_record(src)

    def update_and_reindex_source(
        self,
        actor: AuthenticatedCitizen,
        source_id: UUID,
        payload: DepartmentKnowledgeUpdateInput,
    ) -> DepartmentKnowledgeSourceRecord:
        existing = self._repo.get_source_for_admin(actor.user_id, source_id)
        target_access = payload.access_classification or existing.access_classification
        clean_content = (
            self._validate_content_safety(payload.content_body, target_access)
            if payload.content_body is not None
            else None
        )
        updated = self._repo.update_source(
            actor.user_id,
            source_id,
            expected_version=payload.expected_version,
            title=payload.title.strip() if payload.title else None,
            source_type=payload.source_type,
            jurisdiction_id=payload.jurisdiction_id,
            clear_jurisdiction=payload.clear_jurisdiction,
            content_body=clean_content,
            content_sha256=self._content_hash(clean_content) if clean_content else None,
            effective_from=payload.effective_from,
            effective_to=payload.effective_to,
            retention_until=payload.retention_until,
            access_classification=payload.access_classification,
            cross_department_readable=payload.cross_department_readable,
        )
        self._invalidate_cache(updated.department_id)
        if clean_content is not None or updated.ingestion_status in {"stale", "pending"}:
            return self._index_source_record(updated)
        return updated

    def revoke_source(
        self, actor: AuthenticatedCitizen, source_id: UUID
    ) -> DepartmentKnowledgeSourceRecord:
        revoked = self._repo.revoke_source(actor.user_id, source_id)
        self._invalidate_cache()
        return revoked

    def delete_source(
        self, actor: AuthenticatedCitizen, source_id: UUID
    ) -> DepartmentKnowledgeSourceRecord:
        deleted = self._repo.delete_source(actor.user_id, source_id)
        self._invalidate_cache()
        return deleted

    def reindex_department_sources(
        self, actor: AuthenticatedCitizen, *, department_id: UUID | None = None
    ) -> ReindexKnowledgeResponse:
        if self._embedder.is_configured():
            self._repo.mark_mismatched_sources_stale(
                department_id=department_id,
                active_model=self._embedder.model_name,
                active_version=self._embedder.model_version,
                active_dimensions=self._embedder.dimensions,
            )
        sources = self._repo.list_sources_for_admin(actor.user_id, department_id=department_id)
        active_sources = [
            s for s in sources if s.is_active and s.deleted_at is None and s.revoked_at is None
        ]
        results: list[DepartmentKnowledgeSourceRecord] = []
        indexed = 0
        failed = 0
        for src in active_sources:
            res = self._index_source_record(src)
            results.append(res)
            if res.ingestion_status == "indexed":
                indexed += 1
            else:
                failed += 1
        self._invalidate_cache(department_id)
        return ReindexKnowledgeResponse(
            processed_sources=len(results),
            indexed_sources=indexed,
            failed_sources=failed,
            embedding_model=self._embedder.model_name if self._embedder.is_configured() else None,
            embedding_version=self._embedder.model_version
            if self._embedder.is_configured()
            else None,
            sources=results,
        )

    def _index_source_record(
        self, src: DepartmentKnowledgeSourceRecord
    ) -> DepartmentKnowledgeSourceRecord:
        if not src.is_active or src.deleted_at is not None or src.revoked_at is not None:
            return src
        pieces = chunk_text(src.content_body, max_chars=550, overlap_chars=80)
        if not pieces:
            return self._repo.replace_source_chunks_and_status(
                source_id=src.id,
                ingestion_status="failed_provider",
                embedding_model=None,
                embedding_version=None,
                embedding_dimensions=None,
                chunks=[],
                error_code="EMPTY_CONTENT",
                error_detail="Knowledge source produced no indexable text chunks.",
                expected_version=src.version,
                expected_content_sha256=src.content_sha256,
            )
        try:
            vectors = self._embedder.embed_texts(pieces, task_type="RETRIEVAL_DOCUMENT")
            if len(vectors) != len(pieces):
                raise ModelRuntimeError(
                    "INVALID_MODEL_RESPONSE",
                    "Embedding provider vector count mismatch.",
                    retryable=False,
                )
        except ModelRuntimeError as exc:
            return self._repo.replace_source_chunks_and_status(
                source_id=src.id,
                ingestion_status="failed_provider",
                embedding_model=None,
                embedding_version=None,
                embedding_dimensions=None,
                chunks=[],
                error_code=exc.code,
                error_detail=exc.detail,
                expected_version=src.version,
                expected_content_sha256=src.content_sha256,
            )

        first = vectors[0]
        chunk_rows = [
            {
                "chunk_index": idx,
                "chunk_text": piece,
                "content_sha256": self._content_hash(piece),
                "embedding_values": vec.values,
            }
            for idx, (piece, vec) in enumerate(zip(pieces, vectors, strict=True))
        ]
        return self._repo.replace_source_chunks_and_status(
            source_id=src.id,
            ingestion_status="indexed",
            embedding_model=first.model_name,
            embedding_version=first.model_version,
            embedding_dimensions=first.dimensions,
            chunks=chunk_rows,
            expected_version=src.version,
            expected_content_sha256=src.content_sha256,
        )

    def retrieve_for_department(
        self,
        actor_user_id: UUID,
        *,
        department_id: UUID,
        query: str,
        allowed_jurisdiction_ids: tuple[UUID, ...] | None = None,
        scope_mode: str = "department_all",
        top_k: int = 4,
    ) -> DepartmentKnowledgeSearchResult:
        """ACL-filtered semantic RAG retrieval over active indexed department knowledge."""
        clean_query = query.strip()
        effective_top_k = max(1, top_k)

        def _build_cache_key(
            permitted_sources: list[DepartmentKnowledgeSourceRecord],
        ) -> tuple[Any, ...]:
            snapshot = tuple(
                sorted(
                    (
                        str(s.id),
                        int(s.version),
                        s.content_sha256,
                        s.embedding_version or "",
                        s.ingestion_status,
                    )
                    for s in permitted_sources
                )
            )
            return (
                str(department_id),
                scope_mode,
                tuple(sorted(str(x) for x in (allowed_jurisdiction_ids or ()))),
                self._embedder.model_name,
                self._embedder.model_version,
                self._content_hash(clean_query),
                effective_top_k,
                snapshot,
            )

        fast_sources_fn = getattr(self._repo, "list_permitted_indexed_sources_for_staff", None)
        if callable(fast_sources_fn):
            sources = fast_sources_fn(
                actor_user_id,
                target_department_id=department_id,
                allowed_jurisdiction_ids=allowed_jurisdiction_ids,
                scope_mode=scope_mode,
            )
            if not sources:
                return DepartmentKnowledgeSearchResult(
                    department_id=department_id,
                    query=clean_query,
                    retrieval_mode="no_indexed_sources",
                    reliable=False,
                    notice=(
                        "No active indexed policy or procedure sources are available for your "
                        "scope."
                    ),
                    citations=[],
                )
            cache_key = _build_cache_key(sources)
            with self._cache_lock:
                cached = self._query_cache.get(cache_key)
                if cached is not None:
                    permitted_ids = {s.id for s in sources}
                    if all(c.source_id in permitted_ids for c in cached.citations):
                        self._query_cache.move_to_end(cache_key)
                        return cached.model_copy(update={"cache_hit": True})
                    self._query_cache.pop(cache_key, None)

        sources, chunks = self._repo.list_permitted_indexed_chunks_for_staff(
            actor_user_id,
            target_department_id=department_id,
            allowed_jurisdiction_ids=allowed_jurisdiction_ids,
            scope_mode=scope_mode,
        )
        if not sources or not chunks:
            return DepartmentKnowledgeSearchResult(
                department_id=department_id,
                query=clean_query,
                retrieval_mode="no_indexed_sources",
                reliable=False,
                notice=(
                    "No active indexed policy or procedure sources are available for your scope."
                ),
                citations=[],
            )

        cache_key = _build_cache_key(sources)
        with self._cache_lock:
            cached = self._query_cache.get(cache_key)
            if cached is not None:
                # Re-verify every cached citation belongs to a currently permitted active source
                permitted_ids = {s.id for s in sources}
                if all(c.source_id in permitted_ids for c in cached.citations):
                    self._query_cache.move_to_end(cache_key)
                    return cached.model_copy(update={"cache_hit": True})
                self._query_cache.pop(cache_key, None)

        try:
            query_vecs = self._embedder.embed_texts([clean_query], task_type="RETRIEVAL_QUERY")
            if not query_vecs:
                raise ModelRuntimeError("INVALID_MODEL_RESPONSE", "Empty query embedding response.")
            qvec = query_vecs[0]
        except ModelRuntimeError as exc:
            return DepartmentKnowledgeSearchResult(
                department_id=department_id,
                query=clean_query,
                retrieval_mode="unavailable",
                reliable=False,
                embedding_model=self._embedder.model_name,
                embedding_version=self._embedder.model_version,
                degraded_reason=exc.code,
                notice=(
                    "Embedding provider unavailable; refusing unreliable retrieval fallback. "
                    f"({exc.detail})"
                ),
                citations=[],
            )

        source_map = {s.id: s for s in sources}
        now_ts = datetime.now(UTC)
        scored: list[KnowledgeCitation] = []
        stale_skipped = 0
        for ch in chunks:
            src = source_map.get(ch.source_id)
            if src is None or not src.is_active or src.revoked_at or src.deleted_at:
                continue
            if src.retention_until and src.retention_until <= now_ts:
                continue
            if (
                ch.embedding_values is None
                or ch.embedding_model != qvec.model_name
                or ch.embedding_version != qvec.model_version
                or ch.embedding_dimensions != qvec.dimensions
            ):
                stale_skipped += 1
                continue

            sim = cosine_similarity(qvec.values, ch.embedding_values)
            if sim < _MIN_RELIABLE_SIMILARITY:
                continue
            scored.append(
                KnowledgeCitation(
                    source_id=src.id,
                    chunk_id=ch.id,
                    department_id=src.department_id,
                    department_code=src.department_code,
                    source_key=src.source_key,
                    title=src.title,
                    source_type=src.source_type,
                    version=src.version,
                    access_classification=src.access_classification,
                    effective_from=src.effective_from,
                    effective_to=src.effective_to,
                    similarity_score=round(sim, 4),
                    excerpt=ch.chunk_text[:450],
                )
            )

        scored.sort(key=lambda c: c.similarity_score, reverse=True)
        deduped: list[KnowledgeCitation] = []
        seen_src: set[UUID] = set()
        for item in scored:
            if item.source_id in seen_src:
                continue
            seen_src.add(item.source_id)
            deduped.append(item)
            if len(deduped) >= effective_top_k:
                break

        reliable = len(deduped) > 0
        notice = (
            f"Retrieved {len(deduped)} verified source citation(s) using {qvec.model_name}."
            if reliable
            else (
                "Some sources require reindexing for current embedding model."
                if stale_skipped > 0
                else "No reliable department source matched above similarity threshold."
            )
        )
        result = DepartmentKnowledgeSearchResult(
            department_id=department_id,
            query=clean_query,
            retrieval_mode="vector_rag",
            reliable=reliable,
            notice=notice,
            embedding_model=qvec.model_name,
            embedding_version=qvec.model_version,
            degraded_reason="STALE_EMBEDDING_SPACE"
            if (not reliable and stale_skipped > 0)
            else None,
            cache_hit=False,
            citations=deduped,
        )
        with self._cache_lock:
            self._query_cache[cache_key] = result
            if len(self._query_cache) > _MAX_CACHE_ENTRIES:
                self._query_cache.popitem(last=False)
        return result


def build_department_knowledge_service(
    settings: Settings | None = None,
) -> DepartmentKnowledgeService:
    cfg = settings or get_settings()
    return DepartmentKnowledgeService(
        repo=PostgresKnowledgeRepository(cfg),
        embedder=HttpxEmbeddingTransport(cfg),
        settings=cfg,
    )
