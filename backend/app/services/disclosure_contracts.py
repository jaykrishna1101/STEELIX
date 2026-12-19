"""Typed P4 anonymisation and P6 disclosure-policy contracts.

Developer B's P4 (Anonymisation) and P6 (Roles/Permissions) implementations are not yet
present in the repository. These contracts define strict fail-closed interfaces so P7, I6,
and I5 never bypass disclosure or authorization rules.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol, runtime_checkable

from fastapi import HTTPException, status

from app.core.config import Settings

DEFAULT_K_THRESHOLD = 5

P4_UNAVAILABLE_DETAIL = (
    "Public anonymisation provider (P4) is not active in this environment. "
    "Public disclosure remains fail-closed until P4 is provisioned."
)

P6_UNAVAILABLE_DETAIL = (
    "Central role and disclosure policy provider (P6) is not active for this operation. "
    "Access remains fail-closed until P6 is provisioned."
)


@dataclass(frozen=True)
class SuppressedMetricValue:
    """Result of applying primary + secondary k-anonymity suppression to a cell."""

    raw_count: int
    visible_count: int | None
    suppressed: bool
    suppression_reason: str | None = None


@runtime_checkable
class PublicAnonymisationProvider(Protocol):
    """Typed contract for Developer B's P4 anonymisation & disclosure engine."""

    provider_id: str

    def is_available(self) -> bool:
        """Return True only when an approved P4 anonymisation engine is active."""
        ...

    def require_available(self) -> None:
        """Raise 503 fail-closed if the P4 provider is unavailable."""
        ...

    def apply_cell_suppression(
        self,
        counts: list[int],
        *,
        k_threshold: int = DEFAULT_K_THRESHOLD,
    ) -> list[SuppressedMetricValue]:
        """Apply primary k-threshold suppression and secondary suppression across a partition."""
        ...

    def validate_query_differencing(
        self,
        *,
        active_filter_count: int,
        max_filter_dimensions: int,
        date_from: date | None,
        date_to: date | None,
        max_date_range_days: int,
    ) -> None:
        """Reject narrow query combinations that enable differencing attacks."""
        ...


class SmallCellSuppressionEngine:
    """Deterministic k-threshold + secondary suppression and differencing engine.

    Used by an explicit P4-backed adapter once P4 is enabled, and directly testable in
    automated security suites.
    """

    provider_id = "p4_small_cell_suppression_v1"

    def is_available(self) -> bool:
        return True

    def require_available(self) -> None:
        return None

    def apply_cell_suppression(
        self,
        counts: list[int],
        *,
        k_threshold: int = DEFAULT_K_THRESHOLD,
    ) -> list[SuppressedMetricValue]:
        """Enforce primary (< k) and secondary suppression so hidden cells cannot be deduced.

        If exactly one non-zero cell in a partition falls below `k_threshold`, the next
        smallest non-zero cell is also suppressed (secondary suppression) so `total - sum(visible)`
        cannot reveal the single suppressed cell's exact count.
        """
        if not counts:
            return []

        primary_flags = [0 < c < k_threshold for c in counts]
        primary_suppressed_indices = [i for i, flag in enumerate(primary_flags) if flag]

        secondary_index: int | None = None
        if len(primary_suppressed_indices) == 1:
            non_zero_candidates = [
                (c, i)
                for i, c in enumerate(counts)
                if c >= k_threshold and i != primary_suppressed_indices[0]
            ]
            if non_zero_candidates:
                non_zero_candidates.sort(key=lambda pair: (pair[0], pair[1]))
                secondary_index = non_zero_candidates[0][1]

        results: list[SuppressedMetricValue] = []
        for i, count in enumerate(counts):
            if primary_flags[i]:
                results.append(
                    SuppressedMetricValue(
                        raw_count=count,
                        visible_count=None,
                        suppressed=True,
                        suppression_reason="PRIMARY_K_THRESHOLD",
                    )
                )
            elif secondary_index is not None and i == secondary_index:
                results.append(
                    SuppressedMetricValue(
                        raw_count=count,
                        visible_count=None,
                        suppressed=True,
                        suppression_reason="SECONDARY_DIFFERENCING_GUARD",
                    )
                )
            else:
                results.append(
                    SuppressedMetricValue(
                        raw_count=count,
                        visible_count=count,
                        suppressed=False,
                        suppression_reason=None,
                    )
                )
        return results

    def validate_query_differencing(
        self,
        *,
        active_filter_count: int,
        max_filter_dimensions: int,
        date_from: date | None,
        date_to: date | None,
        max_date_range_days: int,
    ) -> None:
        if active_filter_count > max_filter_dimensions:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"At most {max_filter_dimensions} simultaneous public filter dimensions "
                    "are permitted to prevent query differencing."
                ),
            )
        if date_from is not None and date_to is not None:
            if date_from > date_to:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="date_from must not be later than date_to.",
                )
            span_days = (date_to - date_from).days + 1
            if span_days > max_date_range_days:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Public reporting window cannot exceed {max_date_range_days} days.",
                )
            if span_days < 7:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        "Public reporting window must span at least 7 days to prevent differencing."
                    ),
                )


class UnavailableP4AnonymisationProvider(SmallCellSuppressionEngine):
    """Fail-closed P4 adapter used when P4 anonymisation is not provisioned."""

    provider_id = "p4_unavailable"

    def is_available(self) -> bool:
        return False

    def require_available(self) -> None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=P4_UNAVAILABLE_DETAIL,
        )


def get_p4_anonymisation_provider(settings: Settings) -> PublicAnonymisationProvider:
    """Resolve the active P4 anonymisation provider (fail-closed by default)."""
    if settings.p4_anonymisation_enabled:
        return SmallCellSuppressionEngine()
    return UnavailableP4AnonymisationProvider()


PUBLIC_GRIEVANCE_ALLOWED_FIELDS: frozenset[str] = frozenset(
    {
        "public_reference",
        "public_title",
        "category_id",
        "category_name",
        "subcategory",
        "department_code",
        "department_name",
        "broad_taluka",
        "canonical_status",
        "status_label",
        "priority",
        "filed_month",
        "resolved_at",
    }
)

PUBLIC_GRIEVANCE_EXCLUDED_FIELDS: tuple[str, ...] = (
    "id",
    "citizen_user_id",
    "citizen_name",
    "citizen_email",
    "citizen_phone",
    "description",
    "exact_point",
    "latitude",
    "longitude",
    "locality_address",
    "assigned_officer_id",
    "internal_notes",
    "attachments",
    "audit_events",
    "is_sensitive",
    "identity_hiding",
)


@runtime_checkable
class PublicRecordDisclosurePolicy(Protocol):
    """Typed P6 policy contract governing record-level public grievance release."""

    policy_id: str

    def is_record_release_available(self) -> bool:
        """Return True only when P6 record-level disclosure policy is active."""
        ...

    def require_record_release(self) -> None:
        """Raise 503 fail-closed if P6 record-level disclosure policy is unavailable."""
        ...


class AllowlistedPublicRecordPolicy:
    """Explicit allowlist policy used only when P6 record disclosure is enabled."""

    policy_id = "p6_allowlisted_public_projection_v1"

    def is_record_release_available(self) -> bool:
        return True

    def require_record_release(self) -> None:
        return None


class UnavailableP6RecordDisclosurePolicy:
    """Fail-closed P6 adapter keeping individual grievance publication disabled by default."""

    policy_id = "p6_unavailable"

    def is_record_release_available(self) -> bool:
        return False

    def require_record_release(self) -> None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=P6_UNAVAILABLE_DETAIL,
        )


def get_p6_record_disclosure_policy(settings: Settings) -> PublicRecordDisclosurePolicy:
    """Resolve the active P6 record disclosure policy (fail-closed by default)."""
    if settings.p6_public_record_disclosure_enabled:
        return AllowlistedPublicRecordPolicy()
    return UnavailableP6RecordDisclosurePolicy()
