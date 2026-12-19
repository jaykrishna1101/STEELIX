"""Shared FastAPI dependency providers for Department AI Employee routers."""

from __future__ import annotations

from fastapi import Depends

from app.core.config import Settings, get_settings
from app.features.department_ai.approval_service import (
    AiApprovalService,
    build_ai_approval_service,
)
from app.features.department_ai.classification_service import (
    GrievanceClassificationService,
    build_grievance_classification_service,
)
from app.features.department_ai.conversation_service import (
    DepartmentAiConversationService,
    build_department_ai_conversation_service,
)
from app.features.department_ai.email_service import (
    DepartmentEmailService,
    build_department_email_service,
)
from app.features.department_ai.incident_service import (
    DepartmentIncidentMatchingService,
    build_department_incident_service,
)
from app.features.department_ai.knowledge_service import (
    DepartmentKnowledgeService,
    build_department_knowledge_service,
)
from app.features.department_ai.operations_service import (
    DepartmentOperationsService,
    build_department_operations_service,
)
from app.features.department_ai.service import DepartmentAiService, build_department_ai_service
from app.features.department_ai.supervisor_coordination_service import (
    SupervisorCoordinationService,
    build_supervisor_coordination_service,
)
from app.features.department_ai.work_execution_service import (
    DepartmentWorkExecutionService,
    build_work_execution_service,
)


def get_department_ai_service() -> DepartmentAiService:
    return build_department_ai_service()


def get_department_ai_conversation_service() -> DepartmentAiConversationService:
    return build_department_ai_conversation_service()


def get_grievance_classification_service() -> GrievanceClassificationService:
    return build_grievance_classification_service()


def get_work_execution_service() -> DepartmentWorkExecutionService:
    return build_work_execution_service()


def get_supervisor_coordination_service() -> SupervisorCoordinationService:
    return build_supervisor_coordination_service()


def get_ai_approval_service() -> AiApprovalService:
    return build_ai_approval_service()


def get_department_email_service(
    settings: Settings = Depends(get_settings),
) -> DepartmentEmailService:
    return build_department_email_service(settings)


def get_department_knowledge_service(
    settings: Settings = Depends(get_settings),
) -> DepartmentKnowledgeService:
    return build_department_knowledge_service(settings)


def get_department_incident_service(
    settings: Settings = Depends(get_settings),
) -> DepartmentIncidentMatchingService:
    return build_department_incident_service(settings)


def get_department_operations_service(
    settings: Settings = Depends(get_settings),
) -> DepartmentOperationsService:
    return build_department_operations_service(settings)
