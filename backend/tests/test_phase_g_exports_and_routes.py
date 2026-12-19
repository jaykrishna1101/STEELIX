"""Phase G verification: durable cross-process report exports & modular department_ai route
identity.
"""

from __future__ import annotations

import hashlib
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.features.department_ai import (
    email_routes,
    knowledge_incident_routes,
    operations_routes,
)
from app.features.department_ai.router import (
    get_department_email_service,
    get_department_incident_service,
    get_department_knowledge_service,
    get_department_operations_service,
)
from app.main import create_app
from app.schemas.report_export import CreateReportExportRequest
from app.services import report_export_service
from tests.test_c1_evidence import _InMemoryStorageGateway
from tests.test_i5_report_exports import _sample_o15_response, _staff_scope


def test_durable_report_export_survives_process_store_clear_and_verifies_sha256() -> None:
    report_export_service.clear_export_store_for_tests()
    owner_id = uuid.uuid4()
    other_id = uuid.uuid4()
    actor = AuthenticatedCitizen(user_id=owner_id, email="sup@nanded.gov.in")
    other = AuthenticatedCitizen(user_id=other_id, email="other@nanded.gov.in")
    settings = Settings(p6_export_policy_enabled=True, evidence_storage_bucket="grievance-evidence")
    gateway = _InMemoryStorageGateway()
    persisted_jobs: dict[uuid.UUID, tuple[Any, ...]] = {}

    class _FakeCursor:
        def __init__(self, one: tuple[Any, ...] | None = None) -> None:
            self._one = one

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> _FakeCursor:
            if "INSERT INTO app.report_export_jobs" in sql and params is not None:
                # Reorder params into SELECT column tuple order
                eid = params[0]
                persisted_jobs[eid] = (
                    params[1],  # owner_user_id
                    params[2],  # report_id
                    params[3],  # export_format
                    params[4],  # data_source
                    params[5],  # row_count
                    params[6],  # sha256
                    params[7],  # p1_audit_event_id
                    params[8],  # correlation_id
                    params[9],  # created_at
                    params[10],  # expires_at
                    params[11],  # filename
                    params[12],  # mime_type
                    params[14],  # selected_fields
                    params[15],  # storage_object_key
                    params[16],  # is_cross_department
                    params[17],  # filter_department_id
                    params[18],  # filter_jurisdiction_id
                )
            elif "FROM app.report_export_jobs" in sql and params is not None:
                self._one = persisted_jobs.get(params[0])
            return self

        def fetchone(self) -> tuple[Any, ...] | None:
            return self._one

    class _FakeConn:
        def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> _FakeCursor:
            return _FakeCursor().execute(sql, params)

        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, _settings: Settings | None = None):
        yield _FakeConn()

    scopes = _staff_scope("supervisor")
    with (
        patch("app.services.report_export_service.open_rls_transaction", _fake_rls),
        patch(
            "app.services.report_export_service._load_active_staff_scope",
            return_value=scopes,
        ),
        patch(
            "app.services.report_export_service.record_audit_event",
            return_value=uuid.uuid4(),
        ),
        patch(
            "app.services.report_export_service.officer_performance_service.get_department_performance_comparison",
            return_value=_sample_o15_response(),
        ),
    ):
        meta = report_export_service.create_authorised_export(
            actor,
            CreateReportExportRequest(
                report_id="o15_department_performance",
                export_format="csv",
            ),
            settings,
            storage_gateway=gateway,
            access_token="jwt-token",
        )
        assert meta.export_id in persisted_jobs

        # Simulate worker restart / cross-worker routing by clearing in-process cache
        report_export_service.clear_export_store_for_tests()

        downloaded = report_export_service.download_export_artifact(
            actor,
            meta.export_id,
            settings,
            storage_gateway=gateway,
            access_token="jwt-token",
        )
        assert hashlib.sha256(downloaded.content).hexdigest() == meta.sha256
        assert downloaded.row_count == meta.row_count

        # Non-owner blocked with 403 even on DB lookup
        with pytest.raises(HTTPException) as exc_403:
            report_export_service.download_export_artifact(
                other,
                meta.export_id,
                settings,
                storage_gateway=gateway,
                access_token="jwt-other",
            )
        assert exc_403.value.status_code == 403

        # Tampered storage bytes raise 503 integrity error
        report_export_service.clear_export_store_for_tests()
        obj_key = persisted_jobs[meta.export_id][13]
        gateway.objects[("grievance-evidence", obj_key)]["data"] = b"TAMPERED"
        with pytest.raises(HTTPException) as exc_503:
            report_export_service.download_export_artifact(
                actor,
                meta.export_id,
                settings,
                storage_gateway=gateway,
                access_token="jwt-token",
            )
        assert exc_503.value.status_code == 503

        # Expired DB export returns 410 GONE
        row_list = list(persisted_jobs[meta.export_id])
        row_list[9] = datetime.now(UTC) - timedelta(minutes=1)
        persisted_jobs[meta.export_id] = tuple(row_list)
        with pytest.raises(HTTPException) as exc_410:
            report_export_service.download_export_artifact(
                actor,
                meta.export_id,
                settings,
                storage_gateway=gateway,
                access_token="jwt-token",
            )
        assert exc_410.value.status_code == 410


def test_extracted_department_ai_subrouters_preserve_routes_and_di_identity() -> None:
    app = create_app(Settings())
    paths = set(app.openapi()["paths"].keys())
    for expected in (
        "/api/v1/admin/ai/mailboxes",
        "/api/v1/webhooks/gmail/push",
        "/api/v1/admin/ai/knowledge",
        "/api/v1/officer/ai/incidents/detect",
        "/api/v1/admin/ai/operations",
        "/api/v1/admin/ai/departments/splits/preview",
    ):
        assert expected in paths

    assert email_routes.get_department_email_service is get_department_email_service
    assert (
        knowledge_incident_routes.get_department_knowledge_service
        is get_department_knowledge_service
    )
    assert (
        knowledge_incident_routes.get_department_incident_service is get_department_incident_service
    )
    assert operations_routes.get_department_operations_service is get_department_operations_service
