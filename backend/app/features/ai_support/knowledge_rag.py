"""Hybrid semantic + multilingual keyword RAG store for A02 Citizen Support."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from app.features.ai_support.embeddings import (
    EmbeddingVector,
    SupportEmbeddingProvider,
    UnavailableEmbeddingProvider,
)
from app.features.ai_support.errors import SupportRuntimeError
from app.features.ai_support.knowledge_ingestion import (
    KnowledgeDocument,
    chunk_text,
    load_approved_loksuno_knowledge,
)
from app.features.ai_support.schemas import CitationItem

# Lightweight multilingual/transliteration normalization for hybrid keyword retrieval
_SYNONYM_MAP: dict[str, str] = {
    "शिकायत": "grievance",
    "तक्रार": "grievance",
    "complaint": "grievance",
    "shikayat": "grievance",
    "takrar": "grievance",
    "दर्ज": "submit",
    "नोंद": "submit",
    "file": "submit",
    "register": "submit",
    "स्थिति": "status",
    "स्थिती": "status",
    "track": "track",
    "रसीद": "receipt",
    "पावती": "receipt",
    "pdf": "receipt",
    "विभाग": "department",
    "खाते": "department",
    "पानी": "water",
    "पाणी": "water",
    "pani": "water",
    "गोपनीयता": "privacy",
    "सुलभता": "accessibility",
    "आपातकालीन": "emergency",
    "तातडी": "emergency",
}


def _tokenize_multilingual(text: str) -> set[str]:
    raw_tokens = re.findall(r"[\w\u0900-\u097F]+", text.lower())
    normalized: set[str] = set()
    for tok in raw_tokens:
        if len(tok) <= 1:
            continue
        normalized.add(tok)
        mapped = _SYNONYM_MAP.get(tok)
        if mapped:
            normalized.add(mapped)
    return normalized


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


@dataclass
class KnowledgeChunk:
    """Indexed chunk with provenance and isolated embedding-space metadata."""

    chunk_id: str
    doc_id: str
    title: str
    source_type: str
    authority_rank: int
    jurisdiction_scope: str
    locale: str
    version: str
    source_uri: str
    chunk_index: int
    content: str
    content_sha256: str
    model_name: str | None = None
    model_version: str | None = None
    dimensions: int | None = None
    embedding: list[float] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class KnowledgeSearchHit:
    """Ranked RAG hit with provenance and untrusted-data framing."""

    chunk: KnowledgeChunk
    score: float
    retrieval_mode: str

    def to_citation(self) -> CitationItem:
        origin = (
            "external_government_procedure"
            if self.chunk.source_type in {"public_procedure", "public_contact"}
            else "loksuno_application"
        )
        return CitationItem(
            document_id=self.chunk.doc_id,
            title=self.chunk.title,
            citation_label=f"{self.chunk.title} (v{self.chunk.version})",
            source_origin=origin,
            source_url_or_route=self.chunk.source_uri or "/help",
        )


@dataclass(frozen=True)
class KnowledgeSearchResult:
    """Structured A02 retrieval output with low-confidence flag."""

    hits: list[KnowledgeSearchHit]
    low_confidence: bool
    retrieval_mode: str
    degraded_reason: str | None = None


class SupportKnowledgeStore:
    """In-memory / pgvector-ready hybrid RAG store with strict embedding-space isolation."""

    def __init__(
        self,
        embedding_provider: SupportEmbeddingProvider | None = None,
        *,
        preseed_defaults: bool = True,
    ) -> None:
        self._embedder: SupportEmbeddingProvider = (
            embedding_provider or UnavailableEmbeddingProvider()
        )
        self._docs: dict[str, KnowledgeDocument] = {}
        self._chunks: dict[str, KnowledgeChunk] = {}
        if preseed_defaults:
            self.ingest_documents_sync(load_approved_loksuno_knowledge())

    def ingest_documents_sync(self, docs: list[KnowledgeDocument]) -> dict[str, int]:
        """Synchronously index approved, valid documents (keyword-ready; embeddings added async)."""
        stats = {"indexed": 0, "skipped_invalid": 0, "skipped_unchanged": 0, "removed": 0}
        for doc in docs:
            if not doc.is_valid_at():
                stats["skipped_invalid"] += 1
                if doc.doc_id in self._docs:
                    self._remove_doc_chunks(doc.doc_id)
                    self._docs.pop(doc.doc_id, None)
                    stats["removed"] += 1
                continue

            existing = self._docs.get(doc.doc_id)
            if existing and existing.content_sha256 == doc.content_sha256:
                stats["skipped_unchanged"] += 1
                continue

            if existing:
                self._remove_doc_chunks(doc.doc_id)

            self._docs[doc.doc_id] = doc
            for idx, piece in enumerate(chunk_text(doc.content)):
                cid = f"{doc.doc_id}::c{idx}"
                self._chunks[cid] = KnowledgeChunk(
                    chunk_id=cid,
                    doc_id=doc.doc_id,
                    title=doc.title,
                    source_type=doc.source_type,
                    authority_rank=doc.authority_rank,
                    jurisdiction_scope=doc.jurisdiction_scope,
                    locale=doc.locale,
                    version=doc.version,
                    source_uri=doc.source_uri,
                    chunk_index=idx,
                    content=piece,
                    content_sha256=doc.content_sha256,
                    metadata=dict(doc.metadata),
                )
            stats["indexed"] += 1
        return stats

    async def ingest_documents(self, docs: list[KnowledgeDocument]) -> dict[str, int]:
        """Index documents and compute embeddings when an embedding provider is available."""
        stats = self.ingest_documents_sync(docs)
        pending = [c for c in self._chunks.values() if c.embedding is None]
        if pending and not isinstance(self._embedder, UnavailableEmbeddingProvider):
            try:
                vectors = await self._embedder.embed_texts([c.content for c in pending])
                for chunk, vec in zip(pending, vectors, strict=True):
                    chunk.model_name = vec.model_name
                    chunk.model_version = vec.model_version
                    chunk.dimensions = vec.dimensions
                    chunk.embedding = vec.values
            except SupportRuntimeError:
                pass
        return stats

    def _remove_doc_chunks(self, doc_id: str) -> None:
        to_delete = [cid for cid, c in self._chunks.items() if c.doc_id == doc_id]
        for cid in to_delete:
            del self._chunks[cid]

    def inject_chunk_embedding_for_test(self, chunk_id: str, vec: EmbeddingVector) -> None:
        """Test helper to attach an explicit embedding vector with model/dimension metadata."""
        chunk = self._chunks[chunk_id]
        chunk.model_name = vec.model_name
        chunk.model_version = vec.model_version
        chunk.dimensions = vec.dimensions
        chunk.embedding = vec.values

    async def search(
        self,
        query: str,
        *,
        categories: list[str] | None = None,
        locale: str | None = None,
        top_k: int = 4,
    ) -> KnowledgeSearchResult:
        """Hybrid semantic + multilingual keyword retrieval with authority & validity ranking."""
        query_tokens = _tokenize_multilingual(query)
        query_vec: EmbeddingVector | None = None
        degraded_reason: str | None = None

        if not isinstance(self._embedder, UnavailableEmbeddingProvider):
            try:
                vecs = await self._embedder.embed_texts([query])
                if vecs:
                    query_vec = vecs[0]
            except SupportRuntimeError as exc:
                degraded_reason = exc.code.value

        candidates: list[KnowledgeSearchHit] = []
        used_semantic = False

        for chunk in self._chunks.values():
            doc = self._docs.get(chunk.doc_id)
            if not doc or not doc.is_valid_at():
                continue
            if categories and chunk.source_type not in categories:
                continue

            chunk_tokens = _tokenize_multilingual(f"{chunk.title} {chunk.content}")
            overlap = len(query_tokens & chunk_tokens)
            kw_score = overlap / max(1, len(query_tokens)) if query_tokens else 0.0

            sem_score = 0.0
            if (
                query_vec is not None
                and chunk.embedding is not None
                and chunk.model_name == query_vec.model_name
                and chunk.model_version == query_vec.model_version
                and chunk.dimensions == query_vec.dimensions
            ):
                sem_score = max(0.0, _cosine_similarity(query_vec.values, chunk.embedding))
                used_semantic = True

            # Authority boost (A00 Correction 5: never resolve solely by recency)
            auth_boost = min(chunk.authority_rank, 120) / 1000.0
            locale_boost = 0.03 if locale and chunk.locale == locale else 0.0
            combined = (0.65 * sem_score + 0.35 * kw_score) if used_semantic else kw_score
            if combined <= 0.0:
                continue
            total_score = round(combined + auth_boost + locale_boost, 4)
            candidates.append(
                KnowledgeSearchHit(
                    chunk=chunk,
                    score=total_score,
                    retrieval_mode="hybrid" if used_semantic else "keyword_fallback",
                )
            )

        candidates.sort(key=lambda h: (h.score, h.chunk.authority_rank), reverse=True)
        # Deduplicate by doc_id keeping highest-scoring chunk per document first
        deduped: list[KnowledgeSearchHit] = []
        seen_docs: set[str] = set()
        for hit in candidates:
            if hit.chunk.doc_id not in seen_docs:
                seen_docs.add(hit.chunk.doc_id)
                deduped.append(hit)
            if len(deduped) >= top_k:
                break

        mode = "hybrid" if used_semantic else "keyword_fallback"
        low_conf = not deduped or deduped[0].score < 0.18
        return KnowledgeSearchResult(
            hits=deduped,
            low_confidence=low_conf,
            retrieval_mode=mode,
            degraded_reason=degraded_reason,
        )
