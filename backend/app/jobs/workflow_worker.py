"""Standalone Postgres-backed worker for durable `app.workflow_jobs` execution.

Run locally or as a dedicated container process:
    python -m app.jobs.workflow_worker
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings, get_settings
from app.core.database import open_backend_service_transaction
from app.features.ai_case.guardrails import redact_secrets

logger = logging.getLogger("loksuno.workflow_worker")

WORK_ITEM_JOB_TYPES = frozenset(
    {
        "department_employee_handle_grievance",
        "execute_department_ai_work_item",
        "department_ai.work_execution",
    }
)


@dataclass(frozen=True)
class ClaimedWorkflowJob:
    id: UUID
    job_type: str
    grievance_id: UUID | None
    workflow_run_id: UUID | None
    idempotency_key: str
    attempt_count: int
    lease_owner: str
    lease_until: datetime | None


class WorkflowJobExecutionError(RuntimeError):
    """Structured failure emitted by job handlers for retry / dead-letter handling."""

    def __init__(self, error_code: str, detail: str, *, retryable: bool = True) -> None:
        super().__init__(detail)
        self.error_code = error_code[:80]
        self.detail = detail
        self.retryable = retryable


ClassificationJobRunner = Callable[[ClaimedWorkflowJob], None]
WorkItemJobRunner = Callable[[ClaimedWorkflowJob], None]


class PostgresWorkflowWorker:
    """Fenced SKIP LOCKED Postgres worker executing durable workflow jobs."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        worker_id: str | None = None,
        lease_seconds: int = 120,
        max_attempts: int = 5,
        base_backoff_seconds: float = 5.0,
        poll_interval_seconds: float = 1.0,
        min_job_interval_seconds: float | None = None,
        staged_cleanup_interval_seconds: float | None = None,
        classification_runner: ClassificationJobRunner | None = None,
        work_item_runner: WorkItemJobRunner | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        host = socket.gethostname()[:32] or "worker"
        self._worker_id = worker_id or f"loksuno-worker:{host}:{os.getpid()}:{uuid4().hex[:8]}"
        self._lease_seconds = max(15, lease_seconds)
        self._max_attempts = max(1, max_attempts)
        self._base_backoff_seconds = max(1.0, base_backoff_seconds)
        self._poll_interval_seconds = max(0.05, poll_interval_seconds)
        configured_pacing = (
            self._settings.workflow_worker_min_job_interval_seconds
            if min_job_interval_seconds is None
            else min_job_interval_seconds
        )
        self._min_job_interval_seconds = max(0.0, float(configured_pacing))
        self._staged_cleanup_interval_seconds = (
            max(0.0, float(staged_cleanup_interval_seconds))
            if staged_cleanup_interval_seconds is not None
            else None
        )
        self._last_staged_cleanup_monotonic: float | None = None
        self._stop_event = threading.Event()
        self._classification_runner = classification_runner
        self._work_item_runner = work_item_runner

    @property
    def worker_id(self) -> str:
        return self._worker_id

    @property
    def stop_requested(self) -> bool:
        return self._stop_event.is_set()

    def request_stop(self) -> None:
        """Signal the worker loop to exit cleanly after the current job finishes."""
        self._stop_event.set()

    def claim_next_job(self) -> ClaimedWorkflowJob | None:
        """Atomically claim one eligible PENDING, due FAILED, or expired LEASED workflow job."""
        with open_backend_service_transaction(self._settings) as conn:
            row = conn.execute(
                """
                WITH candidate AS (
                    SELECT j.id
                    FROM app.workflow_jobs j
                    WHERE (
                        (
                            j.status = 'PENDING'
                            AND (j.next_retry_at IS NULL OR j.next_retry_at <= now())
                        )
                        OR (
                            j.status = 'FAILED'
                            AND j.attempt_count < %s
                            AND (j.next_retry_at IS NULL OR j.next_retry_at <= now())
                        )
                        OR (
                            j.status = 'LEASED'
                            AND j.attempt_count < %s
                            AND j.lease_until IS NOT NULL
                            AND j.lease_until <= now()
                        )
                    )
                      AND NOT EXISTS (
                          SELECT 1
                          FROM app.workflow_runs wr
                          WHERE wr.id = j.workflow_run_id
                            AND wr.status = 'CANCELLED'
                      )
                    ORDER BY
                        CASE
                            WHEN COALESCE(
                                (
                                    SELECT g.is_sensitive
                                    FROM app.grievances g
                                    WHERE g.id = j.grievance_id
                                ),
                                false
                            ) THEN 0
                            ELSE 1
                        END ASC,
                        CASE COALESCE(
                            (SELECT g.priority FROM app.grievances g WHERE g.id = j.grievance_id),
                            'MEDIUM'
                        )
                            WHEN 'CRITICAL' THEN 0
                            WHEN 'HIGH' THEN 1
                            WHEN 'MEDIUM' THEN 2
                            ELSE 3
                        END ASC,
                        COALESCE(j.next_retry_at, j.created_at) ASC,
                        j.created_at ASC
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                )
                UPDATE app.workflow_jobs j
                SET status = 'LEASED',
                    lease_owner = %s,
                    lease_until = now() + (%s * interval '1 second'),
                    attempt_count = j.attempt_count + 1,
                    updated_at = now()
                FROM candidate
                WHERE j.id = candidate.id
                RETURNING j.id, j.job_type, j.grievance_id, j.workflow_run_id,
                          j.idempotency_key, j.attempt_count, j.lease_owner, j.lease_until
                """,
                (
                    self._max_attempts,
                    self._max_attempts,
                    self._worker_id,
                    self._lease_seconds,
                ),
            ).fetchone()
            if row is None:
                return None
            return ClaimedWorkflowJob(
                id=row[0],
                job_type=str(row[1]),
                grievance_id=row[2],
                workflow_run_id=row[3],
                idempotency_key=str(row[4]),
                attempt_count=int(row[5]),
                lease_owner=str(row[6]),
                lease_until=row[7],
            )

    def _check_not_cancelled_or_stolen(
        self, conn: Any, job: ClaimedWorkflowJob
    ) -> tuple[bool, str | None]:
        row = conn.execute(
            """
            SELECT j.status, j.lease_owner, j.attempt_count, wr.status
            FROM app.workflow_jobs j
            LEFT JOIN app.workflow_runs wr ON wr.id = j.workflow_run_id
            WHERE j.id = %s
            FOR UPDATE OF j
            """,
            (str(job.id),),
        ).fetchone()
        if row is None:
            return False, "Workflow job deleted."
        j_status, owner, attempt, wf_status = (
            str(row[0]),
            row[1],
            int(row[2]),
            str(row[3] or ""),
        )
        if j_status == "CANCELLED" or wf_status == "CANCELLED":
            return False, "Workflow job or run was cancelled."
        if j_status != "LEASED" or owner != job.lease_owner or attempt != job.attempt_count:
            return False, f"Lease lost or superseded (status={j_status}, owner={owner})."
        return True, None

    def _complete_job(self, job: ClaimedWorkflowJob) -> str:
        with open_backend_service_transaction(self._settings) as conn:
            ok, reason = self._check_not_cancelled_or_stolen(conn, job)
            if not ok:
                logger.info("Skipping completion for job %s: %s", job.id, reason)
                return "skipped"
            upd = conn.execute(
                """
                UPDATE app.workflow_jobs
                SET status = 'COMPLETED',
                    lease_owner = NULL,
                    lease_until = NULL,
                    last_error_code = NULL,
                    updated_at = now()
                WHERE id = %s
                  AND status = 'LEASED'
                  AND lease_owner = %s
                  AND attempt_count = %s
                RETURNING id
                """,
                (str(job.id), job.lease_owner, job.attempt_count),
            ).fetchone()
            return "completed" if upd is not None else "skipped"

    def _fail_job(
        self,
        job: ClaimedWorkflowJob,
        *,
        error_code: str,
        error_detail: str,
        retryable: bool,
    ) -> str:
        terminal = (not retryable) or (job.attempt_count >= self._max_attempts)
        new_status = "DEAD_LETTER" if terminal else "FAILED"
        backoff_s = min(300.0, self._base_backoff_seconds * (2 ** max(0, job.attempt_count - 1)))
        safe_code = redact_secrets(error_code)[:80] or "WORKER_ERROR"
        safe_detail = redact_secrets(error_detail)[:500]
        with open_backend_service_transaction(self._settings) as conn:
            ok, reason = self._check_not_cancelled_or_stolen(conn, job)
            if not ok:
                logger.info("Skipping failure update for job %s: %s", job.id, reason)
                return "skipped"
            upd = conn.execute(
                """
                UPDATE app.workflow_jobs
                SET status = %s,
                    lease_owner = NULL,
                    lease_until = NULL,
                    next_retry_at = CASE
                        WHEN %s = 'FAILED' THEN now() + (%s * interval '1 second')
                        ELSE next_retry_at
                    END,
                    last_error_code = %s,
                    updated_at = now()
                WHERE id = %s
                  AND status = 'LEASED'
                  AND lease_owner = %s
                  AND attempt_count = %s
                RETURNING id
                """,
                (
                    new_status,
                    new_status,
                    backoff_s,
                    safe_code,
                    str(job.id),
                    job.lease_owner,
                    job.attempt_count,
                ),
            ).fetchone()
            if upd is None:
                return "skipped"
            conn.execute(
                """
                SELECT app.append_audit_event(
                    %s::uuid, 'system', %s, 'app.workflow_jobs', %s,
                    'workflow-worker-v1', 'FAILED', %s::jsonb
                )
                """,
                (
                    str(job.grievance_id) if job.grievance_id else None,
                    "workflow_job.dead_lettered"
                    if new_status == "DEAD_LETTER"
                    else "workflow_job.retry_scheduled",
                    str(job.id),
                    json.dumps(
                        {
                            "job_type": job.job_type,
                            "attempt_count": job.attempt_count,
                            "error_code": safe_code,
                            "detail": safe_detail,
                        }
                    ),
                ),
            )
        return "dead_lettered" if new_status == "DEAD_LETTER" else "failed_retry_scheduled"

    def _run_classification_job(self, job: ClaimedWorkflowJob) -> None:
        if self._classification_runner is not None:
            self._classification_runner(job)
            return
        if job.grievance_id is None:
            raise WorkflowJobExecutionError(
                "MISSING_GRIEVANCE_ID",
                f"Classification job {job.id} has no grievance_id.",
                retryable=False,
            )
        from app.features.department_ai.classification_service import (
            build_grievance_classification_service,
        )

        with open_backend_service_transaction(self._settings) as conn:
            row = conn.execute(
                """
                SELECT g.citizen_user_id, g.tracking_ref, g.title,
                       COALESCE(pd.raw_complaint_text, g.public_summary),
                       g.broad_taluka, g.broad_locality, g.category_id,
                       g.department_id, g.jurisdiction_id, g.is_sensitive,
                       g.identity_hiding, g.preferred_language
                FROM app.grievances g
                LEFT JOIN app.grievance_private_details pd ON pd.grievance_id = g.id
                WHERE g.id = %s
                LIMIT 1
                """,
                (str(job.grievance_id),),
            ).fetchone()
        if row is None:
            raise WorkflowJobExecutionError(
                "GRIEVANCE_NOT_FOUND",
                f"Grievance {job.grievance_id} no longer exists.",
                retryable=False,
            )
        actor = AuthenticatedCitizen(user_id=row[0], email="")
        service = build_grievance_classification_service(self._settings)
        triage = service.classify_grievance_after_intake(
            actor=actor,
            grievance_id=job.grievance_id,
            tracking_ref=str(row[1]),
            title=str(row[2]),
            description=str(row[3] or ""),
            broad_taluka=row[4],
            broad_locality=row[5],
            submitted_category_id=str(row[6]),
            submitted_department_id=row[7],
            submitted_jurisdiction_id=row[8],
            is_sensitive=bool(row[9]),
            identity_hiding=bool(row[10]),
            preferred_language=str(row[11] or "en"),
        )
        if triage is None:
            raise WorkflowJobExecutionError(
                "CLASSIFICATION_RUN_FAILED",
                f"Classification failed for grievance {job.grievance_id}.",
                retryable=True,
            )

    def _run_work_item_job(self, job: ClaimedWorkflowJob) -> None:
        if self._work_item_runner is not None:
            self._work_item_runner(job)
            return
        from app.features.department_ai.work_execution_service import build_work_execution_service

        with open_backend_service_transaction(self._settings) as conn:
            row = conn.execute(
                """
                SELECT wi.id, wi.status, g.citizen_user_id,
                       COALESCE((r.checkpoint_state->>'has_remaining_steps')::boolean, false)
                FROM app.department_ai_work_items wi
                JOIN app.grievances g ON g.id = wi.grievance_id
                LEFT JOIN app.department_ai_runs r ON r.id = wi.employee_run_id
                WHERE wi.workflow_job_id = %s
                   OR (%s::uuid IS NOT NULL AND wi.workflow_run_id = %s::uuid)
                   OR (
                       %s::uuid IS NOT NULL
                       AND wi.grievance_id = %s::uuid
                       AND wi.status IN ('QUEUED_FOR_EMPLOYEE', 'BLOCKED_EMPLOYEE_UNAVAILABLE',
                           'FAILED')
                   )
                ORDER BY wi.created_at DESC
                LIMIT 1
                """,
                (
                    str(job.id),
                    str(job.workflow_run_id) if job.workflow_run_id else None,
                    str(job.workflow_run_id) if job.workflow_run_id else None,
                    str(job.grievance_id) if job.grievance_id else None,
                    str(job.grievance_id) if job.grievance_id else None,
                ),
            ).fetchone()
        if row is None:
            raise WorkflowJobExecutionError(
                "WORK_ITEM_NOT_FOUND",
                f"No department work item found for workflow job {job.id}.",
                retryable=False,
            )
        work_item_id, wi_status, citizen_user_id = row[0], str(row[1]), row[2]
        should_resume = bool(row[3]) if len(row) > 3 else False
        if wi_status in {"COMPLETED", "HANDLED"}:
            return
        executor = build_work_execution_service(self._settings)
        out = executor.execute_work_item(
            AuthenticatedCitizen(user_id=citizen_user_id, email=""),
            work_item_id,
            idempotency_key=f"worker:{job.id}:a{job.attempt_count}",
            force_retry=job.attempt_count > 1,
            is_system_worker=True,
            resume_from_checkpoint=should_resume,
        )
        final_wi_status = out.work_item.status
        if final_wi_status == "FAILED":
            err_code = out.error_code or "WORK_ITEM_FAILED"
            retryable = err_code not in {"UNCERTAIN_WRITE_INTERRUPTED", "RUN_REVOKED_OR_CANCELLED"}
            raise WorkflowJobExecutionError(
                err_code,
                out.error_detail or "Department employee execution failed.",
                retryable=retryable,
            )

    def process_job(self, job: ClaimedWorkflowJob) -> str:
        """Execute a single claimed workflow job with pre-execution & post-execution fencing."""
        with open_backend_service_transaction(self._settings) as conn:
            ok, reason = self._check_not_cancelled_or_stolen(conn, job)
            if not ok:
                logger.info("Skipping claimed job %s before execution: %s", job.id, reason)
                return "skipped"

        try:
            if job.job_type == "classify_and_route_grievance":
                self._run_classification_job(job)
            elif job.job_type in WORK_ITEM_JOB_TYPES:
                self._run_work_item_job(job)
            else:
                raise WorkflowJobExecutionError(
                    "UNSUPPORTED_JOB_TYPE",
                    f"Unsupported workflow job_type '{job.job_type}'.",
                    retryable=False,
                )
        except WorkflowJobExecutionError as exc:
            return self._fail_job(
                job,
                error_code=exc.error_code,
                error_detail=exc.detail,
                retryable=exc.retryable,
            )
        except Exception as exc:
            return self._fail_job(
                job,
                error_code=type(exc).__name__[:80],
                error_detail=str(exc) or "Unhandled worker exception.",
                retryable=True,
            )

        return self._complete_job(job)

    def run_staged_evidence_cleanup(self) -> int:
        """Clean expired staged lifecycle evidence while preserving holds and finalized rows."""
        try:
            from app.services.lifecycle_evidence_service import (
                cleanup_expired_staged_lifecycle_evidence,
            )

            summary = cleanup_expired_staged_lifecycle_evidence(settings=self._settings)
            if summary.cleaned_count or summary.storage_errors:
                logger.info(
                    "Staged evidence cleanup sweep: cleaned=%d skipped_hold=%d storage_errors=%d",
                    summary.cleaned_count,
                    summary.skipped_hold_count,
                    summary.storage_errors,
                )
            return summary.cleaned_count
        except Exception as exc:  # pragma: no cover - non-fatal when DB unavailable
            logger.debug("Skipping staged evidence cleanup sweep: %s", exc)
            return 0

    def run_once(self, *, max_jobs: int = 10) -> int:
        """Activate due scheduled splits, sweep due staged uploads, then drain ready jobs."""
        try:
            from app.features.department_ai.operations_repository import (
                PostgresOperationsRepository,
            )

            PostgresOperationsRepository(self._settings).activate_due_department_splits()
        except Exception as exc:  # pragma: no cover - non-fatal when split table absent
            logger.debug("Skipping scheduled split activation check: %s", exc)

        now_mono = time.monotonic()
        if (
            self._staged_cleanup_interval_seconds is not None
            and self._staged_cleanup_interval_seconds > 0
            and (
                self._last_staged_cleanup_monotonic is None
                or (now_mono - self._last_staged_cleanup_monotonic)
                >= self._staged_cleanup_interval_seconds
            )
        ):
            self._last_staged_cleanup_monotonic = now_mono
            self.run_staged_evidence_cleanup()

        processed = 0
        while processed < max_jobs and not self._stop_event.is_set():
            job = self.claim_next_job()
            if job is None:
                break
            if self._min_job_interval_seconds > 0 and processed > 0:
                if self._stop_event.wait(self._min_job_interval_seconds):
                    break
            outcome = self.process_job(job)
            logger.info("Processed job %s (%s): %s", job.id, job.job_type, outcome)
            processed += 1
        return processed

    def run_forever(self, *, max_idle_cycles: int | None = None) -> int:
        """Poll for jobs until stopped via SIGINT/SIGTERM or `max_idle_cycles` reached."""
        total_processed = 0
        idle_cycles = 0
        while not self._stop_event.is_set():
            batch = self.run_once(max_jobs=10)
            total_processed += batch
            if batch > 0:
                idle_cycles = 0
                continue
            idle_cycles += 1
            if max_idle_cycles is not None and idle_cycles >= max_idle_cycles:
                break
            self._stop_event.wait(self._poll_interval_seconds)
        return total_processed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LokSuno durable workflow job worker")
    parser.add_argument("--once", action="store_true", help="Drain ready jobs once and exit")
    parser.add_argument("--poll-interval", type=float, default=1.0)
    parser.add_argument("--lease-seconds", type=int, default=120)
    parser.add_argument("--max-attempts", type=int, default=5)
    parser.add_argument("--staged-cleanup-interval", type=float, default=300.0)
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    worker = PostgresWorkflowWorker(
        lease_seconds=args.lease_seconds,
        max_attempts=args.max_attempts,
        poll_interval_seconds=args.poll_interval,
        staged_cleanup_interval_seconds=args.staged_cleanup_interval,
    )

    def _handle_sig(_signum: int, _frame: Any) -> None:
        logger.info("Shutdown signal received; draining active job...")
        worker.request_stop()

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    if args.once:
        worker.run_once()
        return 0
    worker.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
