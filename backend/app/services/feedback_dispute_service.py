"""Database-backed C9 service for resolution feedback, disputes, and typed O3 boundary."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Protocol

from fastapi import HTTPException, status
from psycopg import Connection, IntegrityError
from psycopg import Error as PsycopgError

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.schemas.feedback_dispute import (
    ELIGIBLE_RESOLUTION_STATUSES,
    GrievanceDisputeItem,
    O3IntegrationStatus,
    ResolutionFeedbackItem,
    ResolutionFeedbackOverviewResponse,
    SubmitDisputeRequest,
    SubmitResolutionFeedbackRequest,
)


@dataclass(frozen=True)
class TransitionHookResult:
    """Result returned by Developer B's canonical O3 status-transition engine."""

    integration_status: O3IntegrationStatus
    transition_applied: bool
    related_status_history_id: uuid.UUID | None = None


class CanonicalTransitionPort(Protocol):
    """Typed boundary contract for Developer B's O3 status-transition engine."""

    integration_status: O3IntegrationStatus

    def request_reopen_from_dispute(
        self,
        conn: Connection,
        *,
        grievance_id: uuid.UUID,
        dispute_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        dispute_reason: str,
    ) -> TransitionHookResult:
        """Process or queue a canonical reopen review without direct citizen override."""
        ...


class PendingO3TransitionAdapter:
    """Default C9 adapter while Developer B's O3 engine is not yet integrated."""

    integration_status: O3IntegrationStatus = "PENDING_O3_ENGINE"

    def request_reopen_from_dispute(
        self,
        conn: Connection,
        *,
        grievance_id: uuid.UUID,
        dispute_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        dispute_reason: str,
    ) -> TransitionHookResult:
        """Keep dispute PENDING without forcing a direct status change on app.grievances."""
        return TransitionHookResult(
            integration_status=self.integration_status,
            transition_applied=False,
            related_status_history_id=None,
        )


DEFAULT_O3_TRANSITION_PORT: CanonicalTransitionPort = PendingO3TransitionAdapter()


def _parse_lookup_ref(ref_or_id: str) -> tuple[uuid.UUID | None, str]:
    """Parse path parameter as UUID or tracking_ref."""
    lookup = ref_or_id.strip()
    if not lookup:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grievance not found.",
        )
    try:
        return uuid.UUID(lookup), lookup
    except ValueError:
        return None, lookup


def _resolve_owned_grievance(
    conn: Connection,
    citizen_user_id: uuid.UUID,
    ref_or_id: str,
) -> tuple[uuid.UUID, str, str]:
    """Resolve grievance ID, tracking_ref, and status strictly for owning citizen."""
    parsed_uuid, lookup = _parse_lookup_ref(ref_or_id)
    if parsed_uuid is not None:
        row = conn.execute(
            """
            SELECT g.id, g.tracking_ref, g.status
            FROM app.grievances g
            WHERE g.id = %s AND g.citizen_user_id = %s;
            """,
            (parsed_uuid, citizen_user_id),
        ).fetchone()
    else:
        row = conn.execute(
            """
            SELECT g.id, g.tracking_ref, g.status
            FROM app.grievances g
            WHERE g.tracking_ref = %s AND g.citizen_user_id = %s;
            """,
            (lookup, citizen_user_id),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grievance not found.",
        )
    return row[0], row[1], row[2]


def _dispute_item_from_row(row: tuple[object, ...], tracking_ref: str) -> GrievanceDisputeItem:
    """Map database dispute row into typed API schema."""
    review_status = str(row[5])
    related_history_id = row[6]
    return GrievanceDisputeItem(
        id=row[0],  # type: ignore[arg-type]
        grievance_id=row[1],  # type: ignore[arg-type]
        tracking_ref=tracking_ref,
        dispute_reason=str(row[2]),
        supporting_explanation=row[3] if row[3] is not None else None,  # type: ignore[arg-type]
        grievance_status_at_dispute=str(row[4]),
        review_status=review_status,  # type: ignore[arg-type]
        related_status_history_id=related_history_id,  # type: ignore[arg-type]
        review_decision_note=row[7] if row[7] is not None else None,  # type: ignore[arg-type]
        reviewed_at=row[8],  # type: ignore[arg-type]
        created_at=row[9],  # type: ignore[arg-type]
        o3_transition_applied=(
            review_status == "ACCEPTED_REOPENED" and related_history_id is not None
        ),
    )


def get_resolution_feedback_overview(
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    settings: Settings | None = None,
    transition_port: CanonicalTransitionPort | None = None,
) -> ResolutionFeedbackOverviewResponse:
    """Return resolution eligibility, existing feedback, and disputes for owned grievance."""
    port = transition_port or DEFAULT_O3_TRANSITION_PORT
    with open_rls_transaction(citizen.user_id, settings) as conn:
        grievance_id, tracking_ref, canonical_status = _resolve_owned_grievance(
            conn, citizen.user_id, ref_or_id
        )

        fb_row = conn.execute(
            """
            SELECT
                id,
                grievance_id,
                grievance_status_at_submission,
                rating,
                resolution_confirmed,
                feedback_comment,
                created_at
            FROM app.grievance_resolution_feedback
            WHERE grievance_id = %s;
            """,
            (grievance_id,),
        ).fetchone()

        dispute_rows = conn.execute(
            """
            SELECT
                id,
                grievance_id,
                dispute_reason,
                supporting_explanation,
                grievance_status_at_dispute,
                review_status,
                related_status_history_id,
                review_decision_note,
                reviewed_at,
                created_at
            FROM app.grievance_disputes
            WHERE grievance_id = %s
            ORDER BY created_at DESC, id DESC;
            """,
            (grievance_id,),
        ).fetchall()

        dispute_evidence_map: dict[uuid.UUID, list] = {}
        attempt_map: dict[uuid.UUID, uuid.UUID | None] = {}
        from app.services.lifecycle_evidence_service import (
            _EVIDENCE_SELECT,
            _row_to_evidence_item,
            lifecycle_tables_available,
        )

        if dispute_rows and lifecycle_tables_available(conn):
            d_ids = [r[0] for r in dispute_rows]
            att_rows = conn.execute(
                """
                SELECT id, resolution_attempt_id
                FROM app.grievance_disputes
                WHERE id = ANY(%s::uuid[]);
                """,
                (d_ids,),
            ).fetchall()
            for did, aid in att_rows:
                attempt_map[did] = aid

            ev_rows = conn.execute(
                f"""
                {_EVIDENCE_SELECT}
                WHERE dispute_id = ANY(%s::uuid[])
                  AND evidence_purpose = 'DISPUTE_EVIDENCE'
                  AND upload_state = 'FINALIZED'
                  AND deleted_at IS NULL
                ORDER BY created_at ASC;
                """,
                (d_ids,),
            ).fetchall()
            for er in ev_rows:
                item = _row_to_evidence_item(er)
                if item.dispute_id is not None:
                    dispute_evidence_map.setdefault(item.dispute_id, []).append(item)

    feedback_item = (
        ResolutionFeedbackItem(
            id=fb_row[0],
            grievance_id=fb_row[1],
            grievance_status_at_submission=fb_row[2],
            rating=int(fb_row[3]),
            resolution_confirmed=bool(fb_row[4]),
            feedback_comment=fb_row[5],
            created_at=fb_row[6],
        )
        if fb_row is not None
        else None
    )

    disputes = [
        _dispute_item_from_row(row, tracking_ref).model_copy(
            update={
                "resolution_attempt_id": attempt_map.get(row[0]),
                "evidence_items": dispute_evidence_map.get(row[0], []),
            }
        )
        for row in dispute_rows
    ]
    has_active_dispute = any(d.review_status in ("PENDING", "UNDER_REVIEW") for d in disputes)
    is_eligible_state = canonical_status in ELIGIBLE_RESOLUTION_STATUSES

    return ResolutionFeedbackOverviewResponse(
        grievance_id=grievance_id,
        tracking_ref=tracking_ref,
        canonical_status=canonical_status,
        eligible_for_feedback=(is_eligible_state and feedback_item is None),
        eligible_for_dispute=(is_eligible_state and not has_active_dispute),
        feedback=feedback_item,
        disputes=disputes,
        has_active_dispute=has_active_dispute,
        o3_integration_status=port.integration_status,
    )


def submit_resolution_feedback(
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    payload: SubmitResolutionFeedbackRequest,
    settings: Settings | None = None,
) -> ResolutionFeedbackItem:
    """Persist immutable satisfaction feedback for an eligible resolved grievance."""
    with open_rls_transaction(citizen.user_id, settings) as conn:
        grievance_id, _tracking_ref, canonical_status = _resolve_owned_grievance(
            conn, citizen.user_id, ref_or_id
        )

        if canonical_status not in ELIGIBLE_RESOLUTION_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Resolution feedback can only be submitted once the grievance is "
                    "RESOLVED or CLOSED."
                ),
            )

        existing = conn.execute(
            """
            SELECT id
            FROM app.grievance_resolution_feedback
            WHERE grievance_id = %s;
            """,
            (grievance_id,),
        ).fetchone()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Feedback has already been submitted for this grievance.",
            )

        try:
            row = conn.execute(
                """
                INSERT INTO app.grievance_resolution_feedback (
                    grievance_id,
                    citizen_user_id,
                    grievance_status_at_submission,
                    rating,
                    resolution_confirmed,
                    feedback_comment
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING
                    id,
                    grievance_id,
                    grievance_status_at_submission,
                    rating,
                    resolution_confirmed,
                    feedback_comment,
                    created_at;
                """,
                (
                    grievance_id,
                    citizen.user_id,
                    canonical_status,
                    payload.rating,
                    payload.resolution_confirmed,
                    payload.feedback_comment,
                ),
            ).fetchone()
        except IntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Feedback has already been submitted for this grievance.",
            ) from exc
        except PsycopgError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Unable to record feedback for the current grievance state.",
            ) from exc

    assert row is not None
    return ResolutionFeedbackItem(
        id=row[0],
        grievance_id=row[1],
        grievance_status_at_submission=row[2],
        rating=int(row[3]),
        resolution_confirmed=bool(row[4]),
        feedback_comment=row[5],
        created_at=row[6],
    )


def submit_resolution_dispute(
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    payload: SubmitDisputeRequest,
    settings: Settings | None = None,
    transition_port: CanonicalTransitionPort | None = None,
) -> GrievanceDisputeItem:
    """Create a pending dispute review request without directly altering grievance status."""
    port = transition_port or DEFAULT_O3_TRANSITION_PORT
    with open_rls_transaction(citizen.user_id, settings) as conn:
        grievance_id, tracking_ref, canonical_status = _resolve_owned_grievance(
            conn, citizen.user_id, ref_or_id
        )

        if canonical_status not in ELIGIBLE_RESOLUTION_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Disputes can only be submitted once the grievance is RESOLVED or CLOSED.",
            )

        active = conn.execute(
            """
            SELECT id
            FROM app.grievance_disputes
            WHERE grievance_id = %s
              AND review_status IN ('PENDING', 'UNDER_REVIEW');
            """,
            (grievance_id,),
        ).fetchone()
        if active is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active dispute review request is already pending for this grievance.",
            )

        try:
            row = conn.execute(
                """
                INSERT INTO app.grievance_disputes (
                    grievance_id,
                    citizen_user_id,
                    grievance_status_at_dispute,
                    dispute_reason,
                    supporting_explanation,
                    review_status
                )
                VALUES (%s, %s, %s, %s, %s, 'PENDING')
                RETURNING
                    id,
                    grievance_id,
                    dispute_reason,
                    supporting_explanation,
                    grievance_status_at_dispute,
                    review_status,
                    related_status_history_id,
                    review_decision_note,
                    reviewed_at,
                    created_at;
                """,
                (
                    grievance_id,
                    citizen.user_id,
                    canonical_status,
                    payload.dispute_reason,
                    payload.supporting_explanation,
                ),
            ).fetchone()
        except IntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active dispute review request is already pending for this grievance.",
            ) from exc
        except PsycopgError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Unable to submit dispute for the current grievance state.",
            ) from exc

        assert row is not None
        dispute_item = _dispute_item_from_row(row, tracking_ref)

        from app.services.lifecycle_evidence_service import finalize_dispute_evidence_in_tx

        linked_attempt_id, ev_count = finalize_dispute_evidence_in_tx(
            conn,
            grievance_id=grievance_id,
            citizen_user_id=citizen.user_id,
            dispute_id=dispute_item.id,
            requested_evidence_ids=list(payload.evidence_ids or []),
            requested_attempt_id=payload.resolution_attempt_id,
        )
        if linked_attempt_id is not None:
            dispute_item = dispute_item.model_copy(
                update={"resolution_attempt_id": linked_attempt_id}
            )
        if ev_count > 0:
            from app.services.lifecycle_evidence_service import (
                _EVIDENCE_SELECT,
                _row_to_evidence_item,
            )

            ev_rows = conn.execute(
                f"""
                {_EVIDENCE_SELECT}
                WHERE dispute_id = %s
                  AND evidence_purpose = 'DISPUTE_EVIDENCE'
                  AND upload_state = 'FINALIZED'
                  AND deleted_at IS NULL
                ORDER BY created_at ASC;
                """,
                (dispute_item.id,),
            ).fetchall()
            dispute_item = dispute_item.model_copy(
                update={"evidence_items": [_row_to_evidence_item(er) for er in ev_rows]}
            )

        # Invoke typed O3 transition hook cleanly; pending adapter keeps status unchanged.
        hook_result = port.request_reopen_from_dispute(
            conn,
            grievance_id=grievance_id,
            dispute_id=dispute_item.id,
            actor_user_id=citizen.user_id,
            dispute_reason=payload.dispute_reason,
        )
        if hook_result.transition_applied and hook_result.related_status_history_id is not None:
            updated = conn.execute(
                """
                UPDATE app.grievance_disputes
                SET review_status = 'ACCEPTED_REOPENED',
                    related_status_history_id = %s,
                    reviewed_at = now()
                WHERE id = %s
                RETURNING
                    id,
                    grievance_id,
                    dispute_reason,
                    supporting_explanation,
                    grievance_status_at_dispute,
                    review_status,
                    related_status_history_id,
                    review_decision_note,
                    reviewed_at,
                    created_at;
                """,
                (hook_result.related_status_history_id, dispute_item.id),
            ).fetchone()
            if updated is not None:
                dispute_item = _dispute_item_from_row(updated, tracking_ref)

    return dispute_item
