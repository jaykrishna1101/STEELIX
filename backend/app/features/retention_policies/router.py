"""Router for P8 Data Retention and Archival Policies."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.retention_policies.schemas import (
    LegalHoldListResponse,
    LegalHoldRequest,
    LegalHoldResponse,
    RetentionExecutionRequest,
    RetentionExecutionResponse,
    RetentionPoliciesListResponse,
    RetentionSimulationRequest,
    RetentionSimulationResponse,
    StagedCleanupExecutionResponse,
)
from app.features.retention_policies.service import (
    execute_retention_policy,
    list_legal_holds,
    list_retention_policies,
    run_staged_evidence_cleanup,
    simulate_retention_run,
    toggle_legal_hold,
)

router = APIRouter(prefix="/retention", tags=["Retention Policies"])


@router.get("/policies", response_model=RetentionPoliciesListResponse)
def get_policies(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> RetentionPoliciesListResponse:
    """Return active statutory data retention policies and count of active holds."""
    return list_retention_policies(user_id=actor.user_id, settings=settings)


@router.post("/simulate", response_model=RetentionSimulationResponse)
def simulate_run(
    payload: RetentionSimulationRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> RetentionSimulationResponse:
    """Execute dry-run simulation of retention policy eligible vs held items."""
    return simulate_retention_run(
        user_id=actor.user_id,
        payload=payload,
        settings=settings,
    )


@router.post("/execute", response_model=RetentionExecutionResponse)
def run_archival(
    payload: RetentionExecutionRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> RetentionExecutionResponse:
    """Execute retention action across expired records with legal hold exclusion."""
    return execute_retention_policy(
        user_id=actor.user_id,
        payload=payload,
        settings=settings,
    )


@router.post("/legal-hold", response_model=LegalHoldResponse)
def place_hold(
    payload: LegalHoldRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> LegalHoldResponse:
    """Place or release a legal/audit hold on a grievance or attachment."""
    return toggle_legal_hold(
        user_id=actor.user_id,
        payload=payload,
        settings=settings,
    )


@router.get("/legal-holds", response_model=LegalHoldListResponse)
def get_legal_holds(
    include_released: bool = False,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> LegalHoldListResponse:
    """List persisted legal holds for governance inspection."""
    return list_legal_holds(
        user_id=actor.user_id,
        include_released=include_released,
        settings=settings,
    )


@router.post("/cleanup-staged", response_model=StagedCleanupExecutionResponse)
def trigger_staged_cleanup(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> StagedCleanupExecutionResponse:
    """Safely clean expired abandoned staged lifecycle evidence while enforcing legal holds."""
    return run_staged_evidence_cleanup(
        user_id=actor.user_id,
        settings=settings,
    )
