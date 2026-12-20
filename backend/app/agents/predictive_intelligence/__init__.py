"""Predictive intelligence, SLA monitoring, and operations agent facade."""

from app.features.department_ai.operations_service import (
    DepartmentOperationsService,
    build_department_operations_service,
)
from app.features.sla_escalation.service import (
    classify_escalation,
    evaluate_and_emit_escalations,
    list_escalations,
)

__all__ = [
    "DepartmentOperationsService",
    "build_department_operations_service",
    "classify_escalation",
    "evaluate_and_emit_escalations",
    "list_escalations",
]
