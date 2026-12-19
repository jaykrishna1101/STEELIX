"""Phase E verification: department splits, routing overrides, tool gates, MCP honesty, RAG
concurrency, CNN gating.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.features.department_ai.catalog import TOOL_CATALOG
from app.features.department_ai.classification_schemas import (
    CatalogueCategoryEntry,
    CatalogueDepartmentEntry,
    CatalogueJurisdictionEntry,
    CatalogueRoutingOverride,
    ClassificationCatalogue,
)
from app.features.department_ai.embedding_client import ConfiguredImageEmbeddingTransport
from app.features.department_ai.incident_service import DepartmentIncidentMatchingService
from app.features.department_ai.knowledge_and_incident_schemas import (
    DepartmentKnowledgeCreateInput,
    DepartmentKnowledgeUpdateInput,
    ServerIncidentCandidate,
)
from app.features.department_ai.knowledge_service import DepartmentKnowledgeService
from app.features.department_ai.operations_repository import PostgresOperationsRepository
from app.features.department_ai.operations_schemas import (
    ApplyDepartmentSplitRequest,
    WorkItemMigrationDecision,
)
from app.features.department_ai.schemas import (
    ConnectorBindingInput,
    DepartmentReferenceOption,
    EscalationPolicy,
    StaffConnectorCapabilityItem,
    ToolGrantInput,
)
from app.features.department_ai.tools import (
    PHASE2_READ_TOOLS,
    PHASE6_PROPOSE_TOOLS,
    Phase2ToolExecutor,
    PinnedToolExecutionContext,
)
from app.features.department_ai.validators import (
    build_effective_prompt_preview,
    derive_staff_runtime_health,
    validate_connector_bindings,
    validate_tool_grants,
)
from app.services.grievance_intake_service import load_category_policy
from tests.test_department_ai_phase6_knowledge_incidents import (
    ADMIN_ID,
    ROADS_DEPT_ID,
    WATER_DEPT_ID,
    WATER_OFFICER_ID,
    FakeMultilingualEmbedder,
    InMemoryIncidentRepo,
    InMemoryKnowledgeRepo,
)

JUR_NORTH = UUID("00000000-0000-0000-0000-000000000101")
JUR_SOUTH = UUID("00000000-0000-0000-0000-000000000102")
ACTOR_ADMIN = AuthenticatedCitizen(user_id=ADMIN_ID, email="admin@loksuno.in")
ACTOR_WATER = AuthenticatedCitizen(user_id=WATER_OFFICER_ID, email="water@loksuno.in")


class _StubCaseReader:
    def __init__(self, records: list[dict[str, Any]]) -> None:
        self._records = records

    def get_scoped_grievance(
        self, ctx: PinnedToolExecutionContext, ref_or_id: str
    ) -> dict[str, Any] | None:
        for r in self._records:
            if (
                r["tracking_ref"].upper() == ref_or_id.strip().upper()
                or r["grievance_id"] == ref_or_id.strip()
            ):
                if r["department_id"] != str(ctx.department_id):
                    return None
                return r
        return None

    def search_scoped_grievances(
        self,
        ctx: PinnedToolExecutionContext,
        *,
        status_filter: str | None,
        priority_filter: str | None,
        query_text: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        out = [r for r in self._records if r["department_id"] == str(ctx.department_id)]
        if status_filter:
            out = [r for r in out if r["canonical_status"].upper() == status_filter.upper()]
        if priority_filter:
            out = [r for r in out if r["priority"].upper() == priority_filter.upper()]
        return out[:limit]

    def get_department_sops(
        self, ctx: PinnedToolExecutionContext, topic: str | None
    ) -> list[dict[str, Any]]:
        return [{"topic": topic or "general", "guideline": "Follow dept SOP."}]

    def evaluate_scoped_sla(
        self, ctx: PinnedToolExecutionContext, ref_or_id: str
    ) -> dict[str, Any] | None:
        rec = self.get_scoped_grievance(ctx, ref_or_id)
        if not rec:
            return None
        return {
            "grievance_id": rec["grievance_id"],
            "sla_health": "ON_TRACK",
            "remaining_hours": 12,
        }


# ---------------------------------------------------------------------------
# 1. RAG Concurrency (Version/Hash Check) & Cache Invalidation
# ---------------------------------------------------------------------------


def test_rag_stale_index_conflict_and_immediate_cache_invalidation() -> None:
    repo = InMemoryKnowledgeRepo()
    embedder = FakeMultilingualEmbedder()
    svc = DepartmentKnowledgeService(repo=repo, embedder=embedder)

    src = svc.create_and_index_source(
        ACTOR_ADMIN,
        DepartmentKnowledgeCreateInput(
            department_id=WATER_DEPT_ID,
            source_key="water-leak-sop",
            title="Pipeline Leak SOP v1",
            source_type="procedure",
            content_body=(
                "Repair main transmission water leak within 24 hours with chlorination flush."
            ),
            access_classification="department_private",
        ),
    )
    assert src.version == 1
    assert src.ingestion_status == "indexed"

    # Simulate concurrent version bump to v2 before a stale worker finishes indexing v1
    updated = svc.update_and_reindex_source(
        ACTOR_ADMIN,
        src.id,
        DepartmentKnowledgeUpdateInput(
            expected_version=1,
            content_body=(
                "Repair main transmission water leak within 12 hours using emergency valve "
                "isolation."
            ),
        ),
    )
    assert updated.version == 2

    with pytest.raises(HTTPException) as exc:
        repo.replace_source_chunks_and_status(
            source_id=src.id,
            ingestion_status="indexed",
            embedding_model=embedder.model_name,
            embedding_version=embedder.model_version,
            embedding_dimensions=embedder.dimensions,
            chunks=[
                {
                    "chunk_index": 0,
                    "chunk_text": "STALE_V1_TEXT",
                    "content_sha256": "deadbeef",
                    "embedding_values": [0.1] * embedder.dimensions,
                }
            ],
            expected_version=1,
            expected_content_sha256=src.content_sha256,
        )
    assert exc.value.status_code == 409

    # Cache hit on v2, then immediate miss/update when edited to v3 or revoked
    res1 = svc.retrieve_for_department(
        WATER_OFFICER_ID,
        department_id=WATER_DEPT_ID,
        query="emergency valve isolation water leak",
    )
    assert res1.reliable is True
    assert res1.cache_hit is False
    assert res1.citations[0].version == 2

    res2 = svc.retrieve_for_department(
        WATER_OFFICER_ID,
        department_id=WATER_DEPT_ID,
        query="emergency valve isolation water leak",
    )
    assert res2.cache_hit is True

    svc.update_and_reindex_source(
        ACTOR_ADMIN,
        src.id,
        DepartmentKnowledgeUpdateInput(
            expected_version=2,
            content_body=(
                "New v3 SOP: valve isolation plus tanker dispatch for emergency water leaks."
            ),
        ),
    )
    res3 = svc.retrieve_for_department(
        WATER_OFFICER_ID,
        department_id=WATER_DEPT_ID,
        query="emergency valve isolation water leak",
    )
    assert res3.cache_hit is False
    assert res3.citations[0].version == 3
    assert "tanker dispatch" in res3.citations[0].excerpt

    svc.revoke_source(ACTOR_ADMIN, src.id)
    res4 = svc.retrieve_for_department(
        WATER_OFFICER_ID,
        department_id=WATER_DEPT_ID,
        query="emergency valve isolation water leak",
    )
    assert res4.reliable is False
    assert res4.citations == []


# ---------------------------------------------------------------------------
# 2. Honest CNN / Visual Similarity Reporting
# ---------------------------------------------------------------------------


def test_cnn_image_similarity_reports_disabled_when_unwired() -> None:
    cfg = Settings(
        enable_cnn_image_similarity=True,
        image_embedding_provider="gemini_multimodal",
        image_embedding_model="multimodalembedding@001",
        gemini_api_key="dummy-key-value-for-unit-test",
    )
    transport = ConfiguredImageEmbeddingTransport(cfg)
    assert transport.is_configured() is False

    inc_repo = InMemoryIncidentRepo()
    g1_id = uuid4()
    g2_id = uuid4()
    now = datetime.now(UTC)
    inc_repo.grievances[g1_id] = ServerIncidentCandidate(
        grievance_id=g1_id,
        tracking_ref="LS-2026-E1",
        citizen_user_id=uuid4(),
        department_id=WATER_DEPT_ID,
        jurisdiction_id=JUR_NORTH,
        jurisdiction_name="Ward North",
        category_id="WATER_LEAK",
        status="SUBMITTED",
        priority="HIGH",
        title="Burst water pipe near station",
        description="Burst water pipe leaking near railway station road.",
        created_at=now,
    )
    inc_repo.grievances[g2_id] = ServerIncidentCandidate(
        grievance_id=g2_id,
        tracking_ref="LS-2026-E2",
        citizen_user_id=uuid4(),
        department_id=WATER_DEPT_ID,
        jurisdiction_id=JUR_NORTH,
        jurisdiction_name="Ward North",
        category_id="WATER_LEAK",
        status="SUBMITTED",
        priority="HIGH",
        title="Broken water main outside station",
        description="Broken water main flooding railway station entrance.",
        created_at=now,
    )

    svc = DepartmentIncidentMatchingService(
        repo=inc_repo,
        embedder=FakeMultilingualEmbedder(),
        image_embedder=transport,
        settings=cfg,
    )
    res = svc.find_related_incidents(ACTOR_WATER, grievance_ref_or_id="LS-2026-E1")
    assert res.image_similarity_enabled is False
    assert "not active" in res.image_similarity_reason.lower()


# ---------------------------------------------------------------------------
# 3. Tool Gate Scopes, Constraints, Approval Modes, & Pinned Incident Scope
# ---------------------------------------------------------------------------


def test_tool_catalog_validation_and_runtime_enforcement() -> None:
    assert "incident.propose_link" not in PHASE2_READ_TOOLS
    assert "incident.propose_link" in PHASE6_PROPOSE_TOOLS
    assert TOOL_CATALOG["incident.propose_link"].is_read_only is False

    bad_issues = validate_tool_grants(
        [
            ToolGrantInput(
                tool_name="case.search",
                permission_mode="allow",
                scope_patterns=[],
                constraints={"unknown_rule": 123, "max_limit": 0},
            )
        ],
        ["grievance_triage"],
    )
    codes = {i.code for i in bad_issues}
    assert "UNSUPPORTED_TOOL_CONSTRAINT" in codes
    assert "INVALID_TOOL_CONSTRAINT" in codes

    ok_issues = validate_tool_grants(
        [
            ToolGrantInput(
                tool_name="case.search",
                permission_mode="allow",
                scope_patterns=["category:WATER_LEAK"],
                constraints={"max_limit": 2, "allowed_statuses": ["SUBMITTED"]},
            )
        ],
        ["grievance_triage"],
    )
    assert ok_issues == []

    g_water_id = str(uuid4())
    g_roads_same_dept_id = str(uuid4())
    reader = _StubCaseReader(
        [
            {
                "grievance_id": g_water_id,
                "tracking_ref": "LS-2026-WAT01",
                "department_id": str(WATER_DEPT_ID),
                "category_id": "WATER_LEAK",
                "canonical_status": "SUBMITTED",
                "priority": "HIGH",
                "jurisdiction_id": str(JUR_NORTH),
                "jurisdiction_name": "Ward North",
                "broad_taluka": "Nanded",
            },
            {
                "grievance_id": g_roads_same_dept_id,
                "tracking_ref": "LS-2026-OTH02",
                "department_id": str(WATER_DEPT_ID),
                "category_id": "SEWER_BLOCK",
                "canonical_status": "RESOLVED",
                "priority": "LOW",
                "jurisdiction_id": str(JUR_SOUTH),
                "jurisdiction_name": "Ward South",
                "broad_taluka": "Nanded",
            },
        ]
    )
    executor = Phase2ToolExecutor(reader)  # type: ignore[arg-type]
    ctx = PinnedToolExecutionContext(
        actor_user_id=WATER_OFFICER_ID,
        department_id=WATER_DEPT_ID,
        source_department_id="WATER_DEPT",
        scope_mode="department_all",
        allowed_jurisdiction_ids=(),
        employee_status="active",
        granted_tools={
            "case.get": "allow",
            "case.search": "allow",
            "copilot_summarise_case": "require_approval",
        },
        tool_scope_patterns={
            "case.get": ["category:WATER_LEAK"],
            "case.search": ["category:WATER_LEAK"],
        },
        tool_constraints={
            "case.search": {"max_limit": 2, "allowed_statuses": ["SUBMITTED"]},
        },
    )

    # require_approval returns honest APPROVAL_REQUIRED instead of ungranted deny
    req_app = executor.execute_gated_call(
        ctx, "copilot_summarise_case", {"ref_or_id": "LS-2026-WAT01"}
    )
    assert req_app.allowed is False
    assert req_app.policy_outcome == "APPROVAL_REQUIRED"
    assert req_app.result_payload["error_code"] == "APPROVAL_REQUIRED"

    # scope_patterns allows WATER_LEAK, denies SEWER_BLOCK
    ok_get = executor.execute_gated_call(ctx, "case.get", {"ref_or_id": "LS-2026-WAT01"})
    assert ok_get.allowed is True
    denied_get = executor.execute_gated_call(ctx, "case.get", {"ref_or_id": "LS-2026-OTH02"})
    assert denied_get.allowed is False
    assert denied_get.result_payload["error_code"] == "TOOL_SCOPE_PATTERN_DENIED"

    # constraints reject exceeding max_limit and forbidden status, and filter search results
    lim_denied = executor.execute_gated_call(ctx, "case.search", {"limit": 5})
    assert lim_denied.allowed is False
    assert lim_denied.result_payload["error_code"] == "TOOL_CONSTRAINT_VIOLATED"

    st_denied = executor.execute_gated_call(ctx, "case.search", {"status": "RESOLVED", "limit": 2})
    assert st_denied.allowed is False
    assert st_denied.result_payload["error_code"] == "TOOL_CONSTRAINT_VIOLATED"

    ok_search = executor.execute_gated_call(ctx, "case.search", {"limit": 2})
    assert ok_search.allowed is True
    assert ok_search.result_payload["count"] == 1
    assert ok_search.result_payload["items"][0]["tracking_ref"] == "LS-2026-WAT01"


def test_incident_tools_enforce_pinned_department_and_jurisdiction_for_multi_dept_actor() -> None:
    inc_repo = InMemoryIncidentRepo()
    # Actor has admin/multi-dept permission in repo, but pinned employee ctx is WATER + JUR_NORTH
    # only
    inc_svc = DepartmentIncidentMatchingService(repo=inc_repo, embedder=FakeMultilingualEmbedder())
    executor = Phase2ToolExecutor(_StubCaseReader([]), incident_service=inc_svc)  # type: ignore[arg-type]

    water_n_id = uuid4()
    water_s_id = uuid4()
    roads_g_id = uuid4()
    now = datetime.now(UTC)
    inc_repo.grievances[water_n_id] = ServerIncidentCandidate(
        grievance_id=water_n_id,
        tracking_ref="LS-2026-WN1",
        citizen_user_id=uuid4(),
        department_id=WATER_DEPT_ID,
        jurisdiction_id=JUR_NORTH,
        jurisdiction_name="North",
        category_id="WATER_LEAK",
        status="SUBMITTED",
        priority="HIGH",
        title="Main burst North",
        description="Water main burst at North market.",
        created_at=now,
    )
    inc_repo.grievances[water_s_id] = ServerIncidentCandidate(
        grievance_id=water_s_id,
        tracking_ref="LS-2026-WS1",
        citizen_user_id=uuid4(),
        department_id=WATER_DEPT_ID,
        jurisdiction_id=JUR_SOUTH,
        jurisdiction_name="South",
        category_id="WATER_LEAK",
        status="SUBMITTED",
        priority="HIGH",
        title="Main burst South",
        description="Water main burst at South market.",
        created_at=now,
    )
    inc_repo.grievances[roads_g_id] = ServerIncidentCandidate(
        grievance_id=roads_g_id,
        tracking_ref="LS-2026-R1",
        citizen_user_id=uuid4(),
        department_id=ROADS_DEPT_ID,
        jurisdiction_id=JUR_NORTH,
        jurisdiction_name="North",
        category_id="ROADS",
        status="SUBMITTED",
        priority="HIGH",
        title="Pothole North",
        description="Pothole on road.",
        created_at=now,
    )

    pinned_ctx = PinnedToolExecutionContext(
        actor_user_id=ADMIN_ID,
        department_id=WATER_DEPT_ID,
        source_department_id="WATER_DEPT",
        scope_mode="selected_jurisdictions",
        allowed_jurisdiction_ids=(JUR_NORTH,),
        employee_status="active",
        granted_tools={
            "detect_related_incidents": "allow",
            "incident.propose_link": "allow",
        },
        tool_scope_patterns={},
    )

    # Other dept grievance denied by pinned_department_id even for multi-dept ADMIN_ID
    cross_dept = executor.execute_gated_call(
        pinned_ctx, "detect_related_incidents", {"ref_or_id": "LS-2026-R1"}
    )
    assert cross_dept.allowed is False
    assert cross_dept.policy_outcome == "DENIED"

    # Candidate pool in North must NOT include JUR_SOUTH grievance
    north_only = executor.execute_gated_call(
        pinned_ctx, "detect_related_incidents", {"ref_or_id": "LS-2026-WN1"}
    )
    assert north_only.allowed is True
    assert north_only.result_payload["candidate_pool_size"] == 0

    # Cross-jurisdiction incident link must be denied under selected_jurisdictions
    cross_jur_link = executor.execute_gated_call(
        pinned_ctx,
        "incident.propose_link",
        {
            "source_grievance_id": str(water_n_id),
            "target_grievance_id": str(water_s_id),
            "explanation": "Should be denied across pinned jurisdiction boundary.",
        },
    )
    assert cross_jur_link.allowed is False
    assert cross_jur_link.policy_outcome == "DENIED"


# ---------------------------------------------------------------------------
# 4. Connector / MCP Honesty
# ---------------------------------------------------------------------------


def test_mcp_connector_warnings_and_non_operational_prompt_preview() -> None:
    mcp_conn = ConnectorBindingInput(
        connector_key="gis-mcp",
        connector_type="mcp",
        display_name="GIS MCP Server",
        endpoint_ref="mcp://gis.internal",
        secret_ref="secret-ref:gis-mcp",
        scopes=["gis.read"],
        is_enabled=True,
    )
    issues = validate_connector_bindings([mcp_conn])
    assert {i.code for i in issues} >= {
        "CONNECTOR_TYPE_NOT_EXECUTABLE",
        "CONNECTOR_UNVERIFIED_WARNING",
    }

    health = derive_staff_runtime_health(
        [
            StaffConnectorCapabilityItem(
                connector_key="gis-mcp",
                connector_type="mcp",
                display_name="GIS MCP Server",
                scopes=["gis.read"],
                is_enabled=True,
                verification_status="unverified",
            )
        ],
        published=True,
    )
    assert health.status == "unverified"
    assert "metadata-only" in health.detail.lower()

    preview = build_effective_prompt_preview(
        employee_name="Water Agent",
        purpose="Help triage water complaints",
        instructions="Follow official policy.",
        department=DepartmentReferenceOption(
            id=WATER_DEPT_ID,
            source_department_id="WATER_DEPT",
            department_name="Water Supply",
        ),
        scope_mode="department_all",
        resolved_jurisdictions=[],
        tool_grants=[],
        connector_bindings=[mcp_conn],
        escalation_policy=EscalationPolicy(),
    )
    assert "NOT executable at runtime" in preview


# ---------------------------------------------------------------------------
# 5. Routing Overrides & Scheduled vs Atomic Department Splits
# ---------------------------------------------------------------------------


def test_catalogue_routing_override_jurisdiction_specificity_and_intake() -> None:
    d_orig, d_north, d_cat = uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)
    catalogue = ClassificationCatalogue(
        catalogue_version="v-test",
        categories=[
            CatalogueCategoryEntry(
                category_id="WATER_LEAK",
                category_name="Water",
                subcategory="Pipe Leak",
                responsible_department_id=d_orig,
                source_department_id="WATER_ORIG",
                department_name="Water Orig",
                sla_days=5,
                sensitive=False,
                identity_hiding=False,
                default_priority="MEDIUM",
                auto_resolution_allowed=True,
            )
        ],
        departments=[
            CatalogueDepartmentEntry(
                department_id=d_orig,
                source_department_id="WATER_ORIG",
                department_name="Water Orig",
            ),
            CatalogueDepartmentEntry(
                department_id=d_north,
                source_department_id="WATER_NORTH",
                department_name="Water North",
            ),
            CatalogueDepartmentEntry(
                department_id=d_cat, source_department_id="WATER_CAT", department_name="Water Cat"
            ),
        ],
        jurisdictions=[
            CatalogueJurisdictionEntry(
                id=JUR_NORTH, jurisdiction_code="TAL_N", name="North", jurisdiction_level="TALUKA"
            ),
            CatalogueJurisdictionEntry(
                id=JUR_SOUTH, jurisdiction_code="TAL_S", name="South", jurisdiction_level="TALUKA"
            ),
        ],
        routing_overrides=[
            CatalogueRoutingOverride(
                category_id="WATER_LEAK",
                jurisdiction_id=None,
                target_department_id=d_cat,
                effective_from=now - timedelta(hours=2),
            ),
            CatalogueRoutingOverride(
                category_id="WATER_LEAK",
                jurisdiction_id=JUR_NORTH,
                target_department_id=d_north,
                effective_from=now - timedelta(hours=1),
            ),
            CatalogueRoutingOverride(
                category_id="WATER_LEAK",
                jurisdiction_id=JUR_SOUTH,
                target_department_id=d_north,
                effective_from=now + timedelta(days=2),
            ),
        ],
    )

    assert catalogue.resolve_department_id("WATER_LEAK", JUR_NORTH) == d_north
    # South falls back to active category-wide override because future South override is not due yet
    assert catalogue.resolve_department_id("WATER_LEAK", JUR_SOUTH) == d_cat

    # Also test grievance intake load_category_policy SQL path with override enabled
    class _FakeCursor:
        def __init__(self, row: tuple[Any, ...]) -> None:
            self._row = row

        def fetchone(self) -> tuple[Any, ...]:
            return self._row

    class _FakeConn:
        def __init__(self) -> None:
            self.queries: list[tuple[str, Any]] = []

        def execute(self, sql: str, params: Any = None) -> _FakeCursor:
            self.queries.append((sql, params))
            if "to_regclass" in sql:
                return _FakeCursor((True,))
            return _FakeCursor(
                (
                    "WATER_LEAK",
                    "Water",
                    "Pipe Leak",
                    d_north,
                    "Water North",
                    False,
                    5,
                    False,
                    False,
                    "HIGH",
                    False,
                )
            )

    fconn = _FakeConn()
    snap = load_category_policy(
        fconn,  # type: ignore[arg-type]
        category_id="WATER_LEAK",
        subcategory="Pipe Leak",
        jurisdiction_id=JUR_NORTH,
    )
    assert snap.department_id == d_north
    assert any("department_routing_overrides" in q[0] for q in fconn.queries)


class _SplitFakeConn:
    """Transactional stub recording SQL operations for apply/activate department splits."""

    def __init__(
        self,
        *,
        src_dept_id: UUID,
        plan_id: UUID,
        eff_at: datetime,
        work_item_id: UUID,
        grievance_id: UUID,
    ) -> None:
        self.src_dept_id = src_dept_id
        self.plan_id = plan_id
        self.eff_at = eff_at
        self.work_item_id = work_item_id
        self.grievance_id = grievance_id
        self.plan_status = "VALIDATED"
        self.src_is_active = True
        self.src_lifecycle = "active"
        self.src_agent_status = "active"
        self.work_item_dept = src_dept_id
        self.work_item_agent: UUID | None = None
        self.work_item_rev: UUID | None = None
        self.grievance_dept = src_dept_id
        self.assignments_inserted = 0
        self.routing_overrides_inserted = 0
        self.executed_sql: list[str] = []

    def execute(self, sql: str, params: Any = None) -> Any:
        self.executed_sql.append(sql)

        class _Res:
            def __init__(self, rows: list[Any], rowcount: int = 1) -> None:
                self._rows = rows
                self.rowcount = rowcount

            def fetchone(self) -> Any:
                return self._rows[0] if self._rows else None

            def fetchall(self) -> list[Any]:
                return self._rows

        if "SELECT id FROM app.department_split_plans WHERE idempotency_key" in sql:
            return _Res([])
        if "FROM app.department_split_plans" in sql and "FOR UPDATE" in sql:
            return _Res(
                [
                    (
                        self.src_dept_id,
                        self.eff_at,
                        self.plan_status,
                        1,
                        [
                            {
                                "source_department_id": "DEPT-WATER-A",
                                "department_name": "Water A",
                                "service_scope": "North",
                                "jurisdiction_ids": [str(JUR_NORTH)],
                                "template_id": None,
                            },
                            {
                                "source_department_id": "DEPT-WATER-B",
                                "department_name": "Water B",
                                "service_scope": "South",
                                "jurisdiction_ids": [str(JUR_SOUTH)],
                                "template_id": None,
                            },
                        ],
                        [
                            {
                                "category_id": "WATER_LEAK",
                                "jurisdiction_id": str(JUR_NORTH),
                                "target_source_department_id": "DEPT-WATER-A",
                            }
                        ],
                    )
                ]
            )
        if (
            "SELECT source_department_id, department_name, lifecycle_status FROM app.departments"
            in sql
        ):
            return _Res([("WATER_SRC", "Water Source", self.src_lifecycle)])
        if "SELECT count(*)" in sql:
            return _Res([(0,)])
        if "SELECT id, status FROM app.department_ai_work_items" in sql:
            return _Res([(self.work_item_id, "QUEUED_FOR_EMPLOYEE")])
        if "SELECT id, department_id FROM app.department_ai_runs" in sql:
            return _Res([])
        if "INSERT INTO app.departments" in sql:
            return _Res([(uuid4(),)])
        if "INSERT INTO app.department_routing_overrides" in sql:
            self.routing_overrides_inserted += 1
            return _Res([])
        if "UPDATE app.department_ai_work_items" in sql and "RETURNING grievance_id" in sql:
            self.work_item_dept = UUID(str(params[0]))
            self.work_item_agent = UUID(str(params[1])) if params[1] else None
            self.work_item_rev = UUID(str(params[2])) if params[2] else None
            return _Res([(self.grievance_id, JUR_NORTH)])
        if "UPDATE app.grievances" in sql:
            self.grievance_dept = UUID(str(params[0]))
            return _Res([])
        if "INSERT INTO app.grievance_assignments" in sql:
            self.assignments_inserted += 1
            return _Res([])
        if "UPDATE app.departments" in sql:
            if len(params) >= 5:
                self.src_lifecycle = str(params[0])
                self.src_is_active = bool(params[1])
            return _Res([])
        if "UPDATE app.department_agents SET status = 'paused'" in sql:
            self.src_agent_status = "paused"
            return _Res([])
        if "UPDATE app.department_split_plans" in sql:
            self.plan_status = str(params[0])
            return _Res([])
        return _Res([])


def test_future_split_stays_scheduled_and_immediate_split_migrates_work_and_grievance() -> None:
    src_dept_id = uuid4()
    plan_id = uuid4()
    wi_id = uuid4()
    g_id = uuid4()
    succ_agent_id = uuid4()
    succ_rev_id = uuid4()

    # Case 1: Future effective_at keeps source dept & agent active, marks plan SCHEDULED
    future_conn = _SplitFakeConn(
        src_dept_id=src_dept_id,
        plan_id=plan_id,
        eff_at=datetime.now(UTC) + timedelta(days=3),
        work_item_id=wi_id,
        grievance_id=g_id,
    )

    class _CtxMgr:
        def __init__(self, conn: _SplitFakeConn) -> None:
            self.conn = conn

        def __enter__(self) -> _SplitFakeConn:
            return self.conn

        def __exit__(self, *args: Any) -> bool:
            return False

    repo = PostgresOperationsRepository(Settings())
    req = ApplyDepartmentSplitRequest(
        expected_plan_version=1,
        idempotency_key="split-e-1",
        retire_source_department=True,
        work_decisions=[
            WorkItemMigrationDecision(
                work_item_id=wi_id,
                action="migrate_to_successor",
                target_source_department_id="DEPT-WATER-A",
            )
        ],
    )

    with (
        patch.object(repo, "_require_admin"),
        patch.object(
            repo, "_provision_successor_in_conn", return_value=(succ_agent_id, succ_rev_id)
        ),
        patch.object(
            repo,
            "list_split_plans",
            return_value=[
                # minimal view returned cleanly after update
                type(
                    "_Plan",
                    (),
                    {
                        "id": plan_id,
                        "plan_status": "SCHEDULED",
                        "source_department_id": src_dept_id,
                    },
                )()
            ],
        ),
        patch(
            "app.features.department_ai.operations_repository.open_rls_transaction",
            return_value=_CtxMgr(future_conn),
        ),
        patch(
            "app.features.department_ai.operations_repository.open_backend_service_transaction",
            return_value=_CtxMgr(future_conn),
        ),
    ):
        repo.apply_department_split(ADMIN_ID, "admin@loksuno.in", plan_id, req)

    assert future_conn.plan_status == "SCHEDULED"
    assert future_conn.src_is_active is True
    assert future_conn.src_agent_status == "active"
    assert future_conn.work_item_dept == src_dept_id
    assert future_conn.grievance_dept == src_dept_id
    assert future_conn.routing_overrides_inserted == 1

    # Case 2: Due effective_at migrates work item agent/rev, grievance.department_id, and assignment
    # provenance
    due_conn = _SplitFakeConn(
        src_dept_id=src_dept_id,
        plan_id=plan_id,
        eff_at=datetime.now(UTC) - timedelta(minutes=5),
        work_item_id=wi_id,
        grievance_id=g_id,
    )
    due_req = ApplyDepartmentSplitRequest(
        expected_plan_version=1,
        idempotency_key="split-e-2",
        retire_source_department=True,
        work_decisions=req.work_decisions,
    )
    with (
        patch.object(repo, "_require_admin"),
        patch.object(
            repo, "_provision_successor_in_conn", return_value=(succ_agent_id, succ_rev_id)
        ),
        patch.object(
            repo,
            "list_split_plans",
            return_value=[type("_Plan", (), {"id": plan_id, "plan_status": "APPLIED"})()],
        ),
        patch(
            "app.features.department_ai.operations_repository.open_rls_transaction",
            return_value=_CtxMgr(due_conn),
        ),
        patch(
            "app.features.department_ai.operations_repository.open_backend_service_transaction",
            return_value=_CtxMgr(due_conn),
        ),
    ):
        repo.apply_department_split(ADMIN_ID, "admin@loksuno.in", plan_id, due_req)

    assert due_conn.plan_status == "APPLIED"
    assert due_conn.src_is_active is False
    assert due_conn.src_agent_status == "paused"
    assert due_conn.work_item_dept != src_dept_id
    assert due_conn.work_item_agent == succ_agent_id
    assert due_conn.work_item_rev == succ_rev_id
    assert due_conn.grievance_dept == due_conn.work_item_dept
    assert due_conn.assignments_inserted == 1
