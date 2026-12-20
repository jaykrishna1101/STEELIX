"""Case memory, RAG, and officer copilot facade delegating to ai_support/ai_case/department_ai."""

from app.features.ai_case.copilot_service import (
    generate_copilot_brief,
    retrieve_officer_sops,
)
from app.features.ai_support.knowledge_rag import (
    KnowledgeChunk,
    KnowledgeSearchHit,
    KnowledgeSearchResult,
    SupportKnowledgeStore,
)
from app.features.department_ai.knowledge_service import (
    DepartmentKnowledgeService,
    build_department_knowledge_service,
)

__all__ = [
    "DepartmentKnowledgeService",
    "KnowledgeChunk",
    "KnowledgeSearchHit",
    "KnowledgeSearchResult",
    "SupportKnowledgeStore",
    "build_department_knowledge_service",
    "generate_copilot_brief",
    "retrieve_officer_sops",
]
