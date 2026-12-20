"""Policy-gated action execution and autonomous post-intake pipeline facade."""

from app.features.department_ai.action_policy_and_execution import (
    ActionPolicyDecision,
    ClaimedWorkItemExecution,
    compute_action_digest,
    evaluate_propose_action_policy,
    sanitize_action_payload,
)
from app.features.department_ai.work_execution_service import (
    DepartmentWorkExecutionService,
    WorkExecutionGraphState,
    build_work_execution_service,
)
from app.services.autonomous_intake_pipeline import run_autonomous_post_intake_agents

__all__ = [
    "ActionPolicyDecision",
    "ClaimedWorkItemExecution",
    "DepartmentWorkExecutionService",
    "WorkExecutionGraphState",
    "build_work_execution_service",
    "compute_action_digest",
    "evaluate_propose_action_policy",
    "run_autonomous_post_intake_agents",
    "sanitize_action_payload",
]
