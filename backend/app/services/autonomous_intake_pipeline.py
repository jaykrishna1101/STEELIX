"""Autonomous post-intake agent pipeline executed on citizen grievance submission."""

from __future__ import annotations

import logging
from uuid import UUID

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_backend_service_transaction
from app.features.department_ai.classification_service import GrievanceClassificationService
from app.features.department_ai.work_execution_service import build_work_execution_service
from app.integrations.observability import trace_agent_span

logger = logging.getLogger("loksuno.autonomous_intake")


def run_autonomous_post_intake_agents(
    *,
    settings: Settings,
    classifier: GrievanceClassificationService,
    actor: AuthenticatedCitizen,
    grievance_id: UUID,
    tracking_ref: str,
    title: str,
    description: str,
    broad_taluka: str | None,
    broad_locality: str | None,
    submitted_category_id: str,
    submitted_department_id: UUID | None = None,
    submitted_jurisdiction_id: UUID | None = None,
    is_sensitive: bool = False,
    identity_hiding: bool = False,
    preferred_language: str = "en",
) -> None:
    """Run intake classification, department AI employee execution, and officer routing."""
    trace_meta = {
        "grievance_id": str(grievance_id),
        "tracking_ref": tracking_ref,
        "submitted_category_id": submitted_category_id,
        "is_sensitive": is_sensitive,
        "preferred_language": preferred_language,
    }
    with trace_agent_span(
        "autonomous_post_intake_pipeline",
        run_type="chain",
        settings=settings,
        metadata=trace_meta,
        tags=["civicresolve", "post_intake", "nagpur"],
        inputs={"tracking_ref": tracking_ref, "category_id": submitted_category_id},
    ):
        try:
            with trace_agent_span(
                "intake_classification_agent",
                run_type="chain",
                settings=settings,
                metadata=trace_meta,
            ):
                classifier.classify_grievance_after_intake(
                    actor=actor,
                    grievance_id=grievance_id,
                    tracking_ref=tracking_ref,
                    title=title,
                    description=description,
                    broad_taluka=broad_taluka,
                    broad_locality=broad_locality,
                    submitted_category_id=submitted_category_id,
                    submitted_department_id=submitted_department_id,
                    submitted_jurisdiction_id=submitted_jurisdiction_id,
                    is_sensitive=is_sensitive,
                    identity_hiding=identity_hiding,
                    preferred_language=preferred_language,
                )
        except Exception:
            logger.exception("Post-intake classification failed for grievance %s", grievance_id)

        queued_work_item_ids: list[UUID] = []
        try:
            with open_backend_service_transaction(settings) as conn:
                rows = conn.execute(
                    """
                    SELECT id
                    FROM app.department_ai_work_items
                    WHERE grievance_id = %s
                      AND status IN ('QUEUED_FOR_EMPLOYEE', 'BLOCKED_EMPLOYEE_UNAVAILABLE')
                    ORDER BY created_at ASC
                    LIMIT 3
                    """,
                    (str(grievance_id),),
                ).fetchall()
                queued_work_item_ids = [row[0] for row in rows if row and row[0] is not None]
        except Exception:
            logger.debug(
                "Skipping department AI work item lookup for grievance %s",
                grievance_id,
                exc_info=True,
            )

        if queued_work_item_ids:
            try:
                with trace_agent_span(
                    "department_ai_work_execution",
                    run_type="chain",
                    settings=settings,
                    metadata={**trace_meta, "work_item_count": len(queued_work_item_ids)},
                ):
                    executor = build_work_execution_service(settings)
                    for work_item_id in queued_work_item_ids:
                        executor.execute_work_item(
                            actor,
                            work_item_id,
                            idempotency_key=f"intake-auto:{grievance_id}:{work_item_id}",
                            is_system_worker=True,
                        )
            except Exception:
                logger.exception(
                    "Autonomous department AI work execution failed for grievance %s",
                    grievance_id,
                )

        try:
            with trace_agent_span(
                "officer_auto_routing",
                run_type="tool",
                settings=settings,
                metadata=trace_meta,
            ):
                with open_backend_service_transaction(settings) as conn:
                    conn.execute(
                        "SELECT app.auto_assign_grievance_to_department_officer(%s)",
                        (str(grievance_id),),
                    )
        except Exception:
            logger.debug(
                "Post-classification officer auto-assignment skipped for grievance %s",
                grievance_id,
                exc_info=True,
            )
