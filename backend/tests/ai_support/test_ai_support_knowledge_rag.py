"""Tests for A02 Citizen Knowledge RAG, ingestion, embeddings, and multilingual retrieval."""

from __future__ import annotations

import uuid

import pytest

from app.features.ai_support.embeddings import EmbeddingVector
from app.features.ai_support.knowledge_ingestion import (
    KnowledgeDocument,
    chunk_text,
    extract_text_from_bytes,
    is_allowed_knowledge_path,
)
from app.features.ai_support.knowledge_rag import SupportKnowledgeStore
from app.features.ai_support.tool_registry import SupportToolRegistry
from app.features.ai_support.tool_validation import ToolExecutionContext


class _FakeEmbeddingProvider:
    def __init__(self, model_name: str, model_version: str, vec: list[float]) -> None:
        self.model_name = model_name
        self.model_version = model_version
        self._vec = vec

    async def embed_texts(self, texts: list[str]) -> list[EmbeddingVector]:
        return [
            EmbeddingVector(
                values=list(self._vec),
                model_name=self.model_name,
                model_version=self.model_version,
                dimensions=len(self._vec),
            )
            for _ in texts
        ]


def test_ingestion_extraction_chunking_and_path_filtering() -> None:
    assert is_allowed_knowledge_path("docs/citizen/faq.md") is True
    assert is_allowed_knowledge_path("docs/reports/internal.md") is False
    assert is_allowed_knowledge_path("docs/db/LOKSUNO_ACTUAL_SCHEMA.md") is False
    assert is_allowed_knowledge_path(".env") is False

    csv_text = extract_text_from_bytes(
        "departments.csv",
        b"department,sla_days\nWater Supply,7\nRoads,14\n",
    )
    assert "Water Supply" in csv_text
    assert "14" in csv_text

    chunks = chunk_text("Para one. " * 80, max_chars=200, overlap_chars=30)
    assert len(chunks) >= 3
    assert all(len(c) <= 220 for c in chunks)


def test_duplicate_prevention_obsolete_exclusion_and_incremental_reindex() -> None:
    store = SupportKnowledgeStore(preseed_defaults=False)
    doc_v1 = KnowledgeDocument(
        doc_id="faq-water",
        title="Water FAQ",
        source_type="faq",
        content="Report leaking water pipes in LokSuno.",
        version="1.0",
    )
    stats1 = store.ingest_documents_sync([doc_v1])
    assert stats1["indexed"] == 1

    # Re-ingesting identical content is skipped
    stats2 = store.ingest_documents_sync([doc_v1])
    assert stats2["skipped_unchanged"] == 1

    # Updating content re-indexes
    doc_v2 = KnowledgeDocument(
        doc_id="faq-water",
        title="Water FAQ",
        source_type="faq",
        content="Report leaking water pipes and billing issues in LokSuno.",
        version="2.0",
    )
    stats3 = store.ingest_documents_sync([doc_v2])
    assert stats3["indexed"] == 1

    # Marking obsolete removes it from the active index
    doc_obs = KnowledgeDocument(
        doc_id="faq-water",
        title="Water FAQ",
        source_type="faq",
        content="Old",
        is_obsolete=True,
    )
    stats4 = store.ingest_documents_sync([doc_obs])
    assert stats4["removed"] == 1


@pytest.mark.anyio
async def test_incompatible_embeddings_are_never_compared() -> None:
    embedder_a = _FakeEmbeddingProvider("model-a", "v1", [1.0, 0.0, 0.0])
    store = SupportKnowledgeStore(embedding_provider=embedder_a, preseed_defaults=False)
    doc = KnowledgeDocument(
        doc_id="doc-a",
        title="Submission Guide",
        source_type="user_guide",
        content="Guide to submitting municipal grievances.",
    )
    await store.ingest_documents([doc])

    # Overwrite chunk with incompatible 4-dim vector from model-b
    store.inject_chunk_embedding_for_test(
        "doc-a::c0",
        EmbeddingVector(
            values=[0.0, 1.0, 0.0, 0.0], model_name="model-b", model_version="v2", dimensions=4
        ),
    )

    # Search with model-a (3-dim): must NOT crash or compare 3-dim with 4-dim
    res = await store.search("unrelatedxyz")
    assert res.retrieval_mode == "keyword_fallback"
    assert res.hits == []


@pytest.mark.anyio
async def test_multilingual_retrieval_authority_ranking_and_tool_execution() -> None:
    registry = SupportToolRegistry()
    ctx = ToolExecutionContext(
        session_id=uuid.uuid4(),
        citizen=None,
        preferred_language="hi",
        trace_id="tr_a02",
    )

    # Hindi/Marathi/transliterated query retrieves grounded guide with real citations
    res_hi = await registry.execute_tool(
        "knowledge_search",
        {"query": "शिकायत दर्ज kaise kare aur PDF receipt kahan milegi", "locale": "hi"},
        ctx,
    )
    assert res_hi.summary.status == "succeeded"
    assert res_hi.data is not None
    assert len(res_hi.data["citations"]) >= 1
    assert res_hi.data["citations"][0]["document_id"].startswith("guide-")

    # Low-confidence query does not fabricate citations
    res_none = await registry.execute_tool(
        "knowledge_search",
        {"query": "quantum spaceship license fee", "locale": "en"},
        ctx,
    )
    assert res_none.summary.status == "succeeded"
    assert res_none.data["low_confidence"] is True
    assert res_none.data["citations"] == []
