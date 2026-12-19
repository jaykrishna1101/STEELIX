"""PostgreSQL implementation of Phase 4 repository (work items, delegation trees & approvals)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.core.config import Settings, get_settings
from app.core.database import open_backend_service_transaction, open_rls_transaction
from app.features.department_ai.phase4_approval_repository import _Phase4ApprovalRepoMixin
from app.features.department_ai.phase4_work_repository import _Phase4WorkRepoMixin


class PostgresPhase4Repository(_Phase4WorkRepoMixin, _Phase4ApprovalRepoMixin):
    """Authoritative PostgreSQL repository enforcing RLS, row locks, & transactional idempotency."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def _open_rls(self, actor_user_id: UUID, settings: Settings | None = None) -> Any:
        return open_rls_transaction(actor_user_id, settings or self._settings)

    def _open_svc(
        self, settings: Settings | None = None, *, actor_user_id: UUID | None = None
    ) -> Any:
        return open_backend_service_transaction(
            settings or self._settings, actor_user_id=actor_user_id
        )

    def _open_tx(self, actor_user_id: UUID, is_system_worker: bool = False) -> Any:
        if is_system_worker:
            return open_backend_service_transaction(self._settings, actor_user_id=actor_user_id)
        return open_rls_transaction(actor_user_id, self._settings)
