"""Allow-listed Citizen Support tool registry and controlled executor (A00/A01)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.features.ai_support.catalog_drafting import lookup_grievance_categories
from app.features.ai_support.catalog_grounding import load_catalog_snapshot
from app.features.ai_support.errors import SupportErrorCode, SupportRuntimeError
from app.features.ai_support.guidance_planner import (
    score_and_find_elements,
    search_application_features,
)
from app.features.ai_support.handoff import (
    HandoffTicketRecord,
    HandoffTicketRepository,
    InMemoryHandoffTicketRepository,
)
from app.features.ai_support.knowledge_rag import SupportKnowledgeStore
from app.features.ai_support.personal_tools import (
    CitizenServicePersonalGrievanceGateway,
    PersonalGrievanceGateway,
    execute_personal_grievance_query,
)
from app.features.ai_support.schemas import DynamicGuideAction, ToolExecutionSummary
from app.features.ai_support.tool_validation import (
    APPROVED_NAVIGATION_REGISTRY,
    ApplicationHelpInput,
    CallbackRequestInput,
    CatalogLookupInput,
    ClearHighlightInput,
    ConsultNavigationAgentInput,
    FindElementInput,
    GetCurrentPageInput,
    GetPageElementsInput,
    GetWorkflowStateInput,
    GrievanceStatusExplanationInput,
    HighlightElementInput,
    HumanHandoffInput,
    InspectElementInput,
    InspectSessionAttachmentsInput,
    KnowledgeSearchInput,
    LanguageSelectionInput,
    LookupGrievanceCatalogInput,
    LookupLandmarkAddressInput,
    PersonalGrievanceLookupInput,
    RequestUserLocationInput,
    ScrollToElementInput,
    SearchApplicationInput,
    StopGuidanceInput,
    StrictToolModel,
    ToolExecutionContext,
    WaitForUserActionInput,
    resolve_approved_navigation_action,
    validate_tool_arguments,
)

ToolHandler = Callable[[StrictToolModel, ToolExecutionContext], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class ToolSpec:
    """Declarative specification for a registered allow-listed tool."""

    name: str
    description: str
    input_schema: type[StrictToolModel]
    requires_auth: bool
    read_only: bool
    idempotent: bool
    timeout_seconds: float
    max_retries: int
    enabled: bool = True
    handler: ToolHandler | None = None


@dataclass(frozen=True)
class ToolCallResult:
    """Validated result of executing (or rejecting) a single tool call."""

    summary: ToolExecutionSummary
    data: dict[str, Any] | None = None


_STATUS_DESCRIPTIONS: dict[str, tuple[str, str, bool]] = {
    "DRAFT": (
        "Draft saved locally or incomplete and not yet submitted.",
        "Review and submit the grievance form.",
        True,
    ),
    "SUBMITTED": (
        "Your grievance has been submitted and awaits initial triage.",
        "Department triage will assign it shortly.",
        False,
    ),
    "TRIAGE_PENDING": (
        "Your grievance is queued for department routing verification.",
        "No action needed from you right now.",
        False,
    ),
    "NEEDS_CLARIFICATION": (
        "The responsible department requested additional details or clarification.",
        "Open your grievance details and reply in the communication thread.",
        True,
    ),
    "ASSIGNED": (
        "Your grievance has been assigned to a department officer.",
        "Field review or action will begin shortly.",
        False,
    ),
    "IN_PROGRESS": (
        "The assigned department is actively working on resolving your grievance.",
        "Track updates in My Grievances.",
        False,
    ),
    "RESOLUTION_PENDING_REVIEW": (
        "Proposed resolution is awaiting supervisor verification.",
        "Final status update will be posted after review.",
        False,
    ),
    "RESOLVED": (
        "The grievance has been marked resolved.",
        "You can submit satisfaction feedback or request a dispute review if unresolved.",
        True,
    ),
    "REOPENED": (
        "The grievance was reopened for further review.",
        "The department is reviewing the reopened case.",
        False,
    ),
    "CLOSED": (
        "The grievance lifecycle is closed.",
        "You may download the PDF receipt for your records.",
        False,
    ),
}


async def _handle_application_help(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, ApplicationHelpInput)
    action = resolve_approved_navigation_action(args.topic_id, locale=ctx.preferred_language)
    entry = APPROVED_NAVIGATION_REGISTRY[args.topic_id]
    requires_sign_in = bool(entry["requires_sign_in"])
    steps = [
        f"Navigate to {action.route} ({action.label}).",
    ]
    if requires_sign_in and not ctx.is_authenticated:
        steps.insert(0, "Sign in via /login using your email Magic Link.")
    return {
        "topic_id": args.topic_id,
        "title": action.label,
        "steps": steps,
        "target_route": action.route,
        "requires_sign_in": requires_sign_in,
        "user_signed_in": ctx.is_authenticated,
    }


async def _handle_grievance_status_explanation(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, GrievanceStatusExplanationInput)
    if args.tracking_ref and not ctx.is_authenticated:
        raise SupportRuntimeError(
            SupportErrorCode.AUTH_REQUIRED,
            locale=ctx.preferred_language,
        )
    meaning, next_step, action_req = _STATUS_DESCRIPTIONS[args.canonical_status]
    route = "/portal?view=my_grievances" if ctx.is_authenticated else "/track"
    return {
        "canonical_status": args.canonical_status,
        "localized_label": args.canonical_status.replace("_", " ").title(),
        "meaning": meaning,
        "next_expected_step": next_step,
        "citizen_action_required": action_req,
        "recommended_route": route,
    }


async def _handle_language_selection(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, LanguageSelectionInput)
    code = args.language_code.strip().lower()
    native_codes = {"en", "hi", "mr"}
    persisted = bool(args.persist_to_profile and ctx.is_authenticated and code in native_codes)
    return {
        "applied_language": code,
        "is_native": code in native_codes,
        "persisted_to_profile": persisted,
    }


class SupportToolRegistry:
    """Explicit allow-listed tool registry preventing arbitrary execution."""

    def __init__(
        self,
        specs: dict[str, ToolSpec] | None = None,
        *,
        knowledge_store: SupportKnowledgeStore | None = None,
        personal_gateway: PersonalGrievanceGateway | None = None,
        handoff_repo: HandoffTicketRepository | None = None,
    ) -> None:
        self._knowledge_store = knowledge_store or SupportKnowledgeStore()
        self._personal_gateway = personal_gateway or CitizenServicePersonalGrievanceGateway()
        self._handoff_repo = handoff_repo or InMemoryHandoffTicketRepository()
        self._specs: dict[str, ToolSpec] = dict(
            specs
            or build_default_tool_specs(
                knowledge_store=self._knowledge_store,
                personal_gateway=self._personal_gateway,
                handoff_repo=self._handoff_repo,
            )
        )
        self._idempotency_cache: dict[tuple[str, str], dict[str, Any]] = {}

    def register_handler(
        self,
        tool_name: str,
        handler: ToolHandler,
        *,
        enabled: bool = True,
    ) -> None:
        """Attach a future A02/A03/A06 module handler without altering orchestrator code."""
        spec = self._specs.get(tool_name)
        if spec is None:
            raise ValueError(f"Unknown tool '{tool_name}' cannot be registered.")
        self._specs[tool_name] = ToolSpec(
            name=spec.name,
            description=spec.description,
            input_schema=spec.input_schema,
            requires_auth=spec.requires_auth,
            read_only=spec.read_only,
            idempotent=spec.idempotent,
            timeout_seconds=spec.timeout_seconds,
            max_retries=spec.max_retries,
            enabled=enabled,
            handler=handler,
        )

    def describe_available_tools(self) -> list[dict[str, Any]]:
        """Return safe tool metadata for LLM structured planning."""
        return [
            {
                "name": s.name,
                "description": s.description,
                "enabled": s.enabled,
                "requires_auth": s.requires_auth,
                "read_only": s.read_only,
            }
            for s in self._specs.values()
        ]

    async def execute_tool(
        self,
        tool_name: str,
        raw_arguments: dict[str, Any],
        ctx: ToolExecutionContext,
    ) -> ToolCallResult:
        """Validate, authorize, and execute an allow-listed tool with timeout & idempotency."""
        started = time.perf_counter()
        spec = self._specs.get(tool_name)
        if spec is None:
            return ToolCallResult(
                summary=ToolExecutionSummary(
                    tool_name=tool_name,
                    status="validation_failed",
                    error_code=SupportErrorCode.TOOL_VALIDATION_FAILED.value,
                    duration_ms=0,
                )
            )

        if spec.requires_auth and not ctx.is_authenticated:
            return ToolCallResult(
                summary=ToolExecutionSummary(
                    tool_name=tool_name,
                    status="denied",
                    error_code=SupportErrorCode.AUTH_REQUIRED.value,
                    duration_ms=0,
                )
            )

        try:
            validated_args = validate_tool_arguments(
                spec.input_schema,
                raw_arguments,
                locale=ctx.preferred_language,
            )
        except SupportRuntimeError as exc:
            return ToolCallResult(
                summary=ToolExecutionSummary(
                    tool_name=tool_name,
                    status="validation_failed",
                    error_code=exc.code.value,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                )
            )

        if not spec.enabled or spec.handler is None:
            return ToolCallResult(
                summary=ToolExecutionSummary(
                    tool_name=tool_name,
                    status="unavailable",
                    error_code=SupportErrorCode.TOOL_UNAVAILABLE.value,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                )
            )

        idem_key = getattr(validated_args, "idempotency_key", None)
        cache_key = (f"{ctx.session_id}:{tool_name}", str(idem_key)) if idem_key else None
        if cache_key and cache_key in self._idempotency_cache:
            return ToolCallResult(
                summary=ToolExecutionSummary(
                    tool_name=tool_name,
                    status="succeeded",
                    duration_ms=0,
                ),
                data=self._idempotency_cache[cache_key],
            )

        attempts = (spec.max_retries + 1) if spec.idempotent else 1
        last_code = SupportErrorCode.TOOL_TIMEOUT
        for _ in range(attempts):
            try:
                result = await asyncio.wait_for(
                    spec.handler(validated_args, ctx),
                    timeout=spec.timeout_seconds,
                )
                if cache_key:
                    self._idempotency_cache[cache_key] = result
                return ToolCallResult(
                    summary=ToolExecutionSummary(
                        tool_name=tool_name,
                        status="succeeded",
                        duration_ms=int((time.perf_counter() - started) * 1000),
                    ),
                    data=result,
                )
            except TimeoutError:
                last_code = SupportErrorCode.TOOL_TIMEOUT
            except SupportRuntimeError as exc:
                if exc.code == SupportErrorCode.AUTH_REQUIRED:
                    err_status = "denied"
                elif exc.code in {
                    SupportErrorCode.INVALID_NAVIGATION_TOPIC,
                    SupportErrorCode.TOOL_VALIDATION_FAILED,
                    SupportErrorCode.UNEXPECTED_AUTH_PARAMETER,
                }:
                    err_status = "validation_failed"
                else:
                    err_status = "failed"
                return ToolCallResult(
                    summary=ToolExecutionSummary(
                        tool_name=tool_name,
                        status=err_status,
                        error_code=exc.code.value,
                        duration_ms=int((time.perf_counter() - started) * 1000),
                    )
                )
            except Exception:
                last_code = SupportErrorCode.INTERNAL_ERROR

        return ToolCallResult(
            summary=ToolExecutionSummary(
                tool_name=tool_name,
                status="timed_out" if last_code == SupportErrorCode.TOOL_TIMEOUT else "failed",
                error_code=last_code.value,
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
        )


def _make_knowledge_search_handler(store: SupportKnowledgeStore) -> ToolHandler:
    async def _handle_knowledge_search(
        args: StrictToolModel,
        ctx: ToolExecutionContext,
    ) -> dict[str, Any]:
        assert isinstance(args, KnowledgeSearchInput)
        result = await store.search(
            args.query,
            categories=args.categories or None,
            locale=args.locale or ctx.preferred_language,
            top_k=args.limit,
        )
        return {
            "retrieval_mode": result.retrieval_mode,
            "low_confidence": result.low_confidence,
            "degraded_reason": result.degraded_reason,
            "citations": [h.to_citation().model_dump(mode="json") for h in result.hits],
            "snippets": [
                {
                    "source_id": h.chunk.doc_id,
                    "title": h.chunk.title,
                    "authority_rank": h.chunk.authority_rank,
                    "version": h.chunk.version,
                    "score": h.score,
                    "content": h.chunk.content,
                }
                for h in result.hits
            ],
        }

    return _handle_knowledge_search


def _make_personal_grievance_handler(gateway: PersonalGrievanceGateway) -> ToolHandler:
    async def _handle_personal_grievance_lookup(
        args: StrictToolModel,
        ctx: ToolExecutionContext,
    ) -> dict[str, Any]:
        assert isinstance(args, PersonalGrievanceLookupInput)
        if ctx.citizen is None:
            raise SupportRuntimeError(
                SupportErrorCode.AUTH_REQUIRED,
                locale=ctx.preferred_language,
            )
        return execute_personal_grievance_query(
            gateway,
            ctx.citizen,
            args,
            locale=ctx.preferred_language,
        )

    return _handle_personal_grievance_lookup


def _make_handoff_handler(repo: HandoffTicketRepository) -> ToolHandler:
    async def _handle_human_handoff(
        args: StrictToolModel,
        ctx: ToolExecutionContext,
    ) -> dict[str, Any]:
        import uuid as _uuid
        from datetime import UTC, datetime

        assert isinstance(args, HumanHandoffInput)
        if not args.consent_to_share_summary:
            raise SupportRuntimeError(
                SupportErrorCode.TOOL_VALIDATION_FAILED,
                "Explicit citizen consent is required before human handoff.",
                locale=ctx.preferred_language,
            )
        existing = repo.get_by_idempotency(ctx.session_id, args.idempotency_key)
        if existing is not None:
            return {
                "ticket_id": str(existing.ticket_id),
                "status": existing.status,
                "request_type": existing.request_type,
            }
        now = datetime.now(UTC)
        ticket = HandoffTicketRecord(
            ticket_id=_uuid.uuid4(),
            session_id=ctx.session_id,
            owner_user_id=ctx.citizen.user_id if ctx.citizen else None,
            request_type="human_handoff",
            status="QUEUED",
            consent_to_share_summary=True,
            summary=args.summary,
            preferred_language=args.preferred_language,
            idempotency_key=args.idempotency_key,
            created_at=now,
            updated_at=now,
        )
        repo.create(ticket)
        return {
            "ticket_id": str(ticket.ticket_id),
            "status": ticket.status,
            "request_type": ticket.request_type,
        }

    return _handle_human_handoff


def _make_callback_handler(repo: HandoffTicketRepository) -> ToolHandler:
    async def _handle_callback_request(
        args: StrictToolModel,
        ctx: ToolExecutionContext,
    ) -> dict[str, Any]:
        import uuid as _uuid
        from datetime import UTC, datetime

        assert isinstance(args, CallbackRequestInput)
        if not args.consent_to_share_summary:
            raise SupportRuntimeError(
                SupportErrorCode.TOOL_VALIDATION_FAILED,
                "Explicit citizen consent is required before callback scheduling.",
                locale=ctx.preferred_language,
            )
        existing = repo.get_by_idempotency(ctx.session_id, args.idempotency_key)
        if existing is not None:
            return {
                "ticket_id": str(existing.ticket_id),
                "status": existing.status,
                "request_type": existing.request_type,
            }
        now = datetime.now(UTC)
        ticket = HandoffTicketRecord(
            ticket_id=_uuid.uuid4(),
            session_id=ctx.session_id,
            owner_user_id=ctx.citizen.user_id if ctx.citizen else None,
            request_type="callback_request",
            status="CALLBACK_SCHEDULED",
            consent_to_share_summary=True,
            summary=args.topic_summary,
            preferred_language=args.preferred_language,
            preferred_time_window=args.preferred_time_window,
            contact_hint=args.contact_phone_or_hint,
            idempotency_key=args.idempotency_key,
            created_at=now,
            updated_at=now,
        )
        repo.create(ticket)
        return {
            "ticket_id": str(ticket.ticket_id),
            "status": ticket.status,
            "request_type": ticket.request_type,
        }

    return _handle_callback_request


def build_default_tool_specs(
    *,
    knowledge_store: SupportKnowledgeStore | None = None,
    personal_gateway: PersonalGrievanceGateway | None = None,
    handoff_repo: HandoffTicketRepository | None = None,
) -> dict[str, ToolSpec]:
    """Create the A00 allow-listed tool specs (A01-A06 enabled)."""
    store = knowledge_store or SupportKnowledgeStore()
    gateway = personal_gateway or CitizenServicePersonalGrievanceGateway()
    h_repo = handoff_repo or InMemoryHandoffTicketRepository()
    return {
        "knowledge_search": ToolSpec(
            name="knowledge_search",
            description="Search curated LokSuno guides, FAQs, categories, and policies (A02).",
            input_schema=KnowledgeSearchInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=3.0,
            max_retries=1,
            enabled=True,
            handler=_make_knowledge_search_handler(store),
        ),
        "personal_grievance_lookup": ToolSpec(
            name="personal_grievance_lookup",
            description=(
                "Read-only lookup of signed-in citizen's own grievances (A03). "
                "Supports lookup_mode ('summary_counts' for totals/how-many questions, "
                "'list_recent', 'latest', 'by_reference', 'filtered') and "
                "status_filter ('all', 'under_review', 'in_progress', 'resolved', 'closed')."
            ),
            input_schema=PersonalGrievanceLookupInput,
            requires_auth=True,
            read_only=True,
            idempotent=True,
            timeout_seconds=3.0,
            max_retries=1,
            enabled=True,
            handler=_make_personal_grievance_handler(gateway),
        ),
        "grievance_status_explanation": ToolSpec(
            name="grievance_status_explanation",
            description="Explain canonical LokSuno grievance status and expected next steps.",
            input_schema=GrievanceStatusExplanationInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.5,
            max_retries=1,
            enabled=True,
            handler=_handle_grievance_status_explanation,
        ),
        "application_help": ToolSpec(
            name="application_help",
            description="Provide verified route guidance from APPROVED_NAVIGATION_REGISTRY.",
            input_schema=ApplicationHelpInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=1,
            enabled=True,
            handler=_handle_application_help,
        ),
        "lookup_grievance_categories": ToolSpec(
            name="lookup_grievance_categories",
            description=(
                "Lookup official grievance categories, subcategories, responsible departments, "
                "and target SLAs from the Nagpur LokSuno database catalog."
            ),
            input_schema=CatalogLookupInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=1,
            enabled=True,
            handler=_handle_lookup_grievance_categories,
        ),
        "language_selection": ToolSpec(
            name="language_selection",
            description="Resolve or update preferred portal language.",
            input_schema=LanguageSelectionInput,
            requires_auth=False,
            read_only=False,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=0,
            enabled=True,
            handler=_handle_language_selection,
        ),
        "human_handoff_request": ToolSpec(
            name="human_handoff_request",
            description="Request human support handoff with explicit citizen consent (A06).",
            input_schema=HumanHandoffInput,
            requires_auth=False,
            read_only=False,
            idempotent=True,
            timeout_seconds=4.0,
            max_retries=0,
            enabled=True,
            handler=_make_handoff_handler(h_repo),
        ),
        "callback_request": ToolSpec(
            name="callback_request",
            description="Request asynchronous support callback with explicit consent (A06).",
            input_schema=CallbackRequestInput,
            requires_auth=False,
            read_only=False,
            idempotent=True,
            timeout_seconds=4.0,
            max_retries=0,
            enabled=True,
            handler=_make_callback_handler(h_repo),
        ),
        "get_current_page": ToolSpec(
            name="get_current_page",
            description="Return live observed route, title, workflow stage, and dialogs.",
            input_schema=GetCurrentPageInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=0,
            enabled=True,
            handler=_handle_get_current_page,
        ),
        "get_page_elements": ToolSpec(
            name="get_page_elements",
            description="List visible safe UI elements on the current rendered page.",
            input_schema=GetPageElementsInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=0,
            enabled=True,
            handler=_handle_get_page_elements,
        ),
        "search_application": ToolSpec(
            name="search_application",
            description="Search LokSuno features, routes, and controls across pages.",
            input_schema=SearchApplicationInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=0,
            enabled=True,
            handler=_handle_search_application,
        ),
        "find_element": ToolSpec(
            name="find_element",
            description="Find live page elements by label, purpose, position, tone, or state.",
            input_schema=FindElementInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=0,
            enabled=True,
            handler=_handle_find_element,
        ),
        "inspect_element": ToolSpec(
            name="inspect_element",
            description="Inspect semantic metadata and live state of a specific element_id.",
            input_schema=InspectElementInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=0,
            enabled=True,
            handler=_handle_inspect_element,
        ),
        "highlight_element": ToolSpec(
            name="highlight_element",
            description="Highlight a validated visible element_id with an explanatory tooltip.",
            input_schema=HighlightElementInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=0,
            enabled=True,
            handler=_handle_highlight_element,
        ),
        "scroll_to_element": ToolSpec(
            name="scroll_to_element",
            description="Scroll a validated element_id into view without auto-clicking it.",
            input_schema=ScrollToElementInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=0,
            enabled=True,
            handler=_handle_scroll_to_element,
        ),
        "get_workflow_state": ToolSpec(
            name="get_workflow_state",
            description="Inspect multi-turn guidance session state and completed milestones.",
            input_schema=GetWorkflowStateInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=0,
            enabled=True,
            handler=_handle_get_workflow_state,
        ),
        "wait_for_user_action": ToolSpec(
            name="wait_for_user_action",
            description="Pause guidance and wait for citizen interaction on a highlighted target.",
            input_schema=WaitForUserActionInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=0,
            enabled=True,
            handler=_handle_wait_for_user_action,
        ),
        "clear_highlight": ToolSpec(
            name="clear_highlight",
            description="Clear the active spotlight highlight.",
            input_schema=ClearHighlightInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=0,
            enabled=True,
            handler=_handle_clear_highlight,
        ),
        "stop_guidance": ToolSpec(
            name="stop_guidance",
            description="Stop the active interactive guidance session cleanly.",
            input_schema=StopGuidanceInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=0,
            enabled=True,
            handler=_handle_stop_guidance,
        ),
        "consult_navigation_agent": ToolSpec(
            name="consult_navigation_agent",
            description=(
                "Query the UI Navigation Sub-Agent (which knows all pages and live DOM elements) "
                "to locate, explain, and highlight the exact UI element for a citizen's goal."
            ),
            input_schema=ConsultNavigationAgentInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=5.0,
            max_retries=0,
            enabled=True,
            handler=_handle_consult_navigation_agent,
        ),
        "lookup_grievance_catalog": ToolSpec(
            name="lookup_grievance_catalog",
            description=(
                "Query live LokSuno grievance categories, subcategories, responsible departments, "
                "SLAs, and Taluka jurisdictions to route drafts accurately."
            ),
            input_schema=LookupGrievanceCatalogInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=3.0,
            max_retries=0,
            enabled=True,
            handler=_handle_lookup_grievance_catalog,
        ),
        "request_user_location": ToolSpec(
            name="request_user_location",
            description=(
                "Request browser GPS location access from the citizen, waiting for their accept or "
                "reject decision. Never invent placeholder locations."
            ),
            input_schema=RequestUserLocationInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=3.0,
            max_retries=0,
            enabled=True,
            handler=_handle_request_user_location,
        ),
        "lookup_landmark_address": ToolSpec(
            name="lookup_landmark_address",
            description=(
                "Resolve a citizen's local landmark, chowk, or colloquial road name against map "
                "geocoding while preserving local aliases alongside official road names."
            ),
            input_schema=LookupLandmarkAddressInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=8.0,
            max_retries=0,
            enabled=True,
            handler=_handle_lookup_landmark_address,
        ),
        "inspect_session_attachments": ToolSpec(
            name="inspect_session_attachments",
            description=(
                "Inspect summaries, tracking references, and extracted text from citizen-uploaded "
                "PDF receipts or evidence images attached in the current support session."
            ),
            input_schema=InspectSessionAttachmentsInput,
            requires_auth=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=2.0,
            max_retries=0,
            enabled=True,
            handler=_handle_inspect_session_attachments,
        ),
    }


async def _handle_get_current_page(
    _args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    obs = ctx.page_observation
    if obs is None:
        return {"available": False, "route": "/", "page_title": "LokSuno"}
    return {
        "available": True,
        "revision": obs.revision,
        "route": obs.route,
        "page_title": obs.page_title,
        "workflow_stage": obs.workflow_stage,
        "is_mobile": obs.viewport.is_mobile,
        "open_dialogs": obs.open_dialogs,
        "validation_messages": obs.validation_messages,
    }


async def _handle_get_page_elements(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, GetPageElementsInput)
    obs = ctx.page_observation
    if obs is None:
        return {"elements": [], "count": 0}
    items = [
        el.model_dump(mode="json")
        for el in obs.elements
        if (not args.element_type or el.element_type == args.element_type)
        and (not args.enabled_only or el.enabled)
    ]
    return {"elements": items, "count": len(items)}


async def _handle_search_application(
    args: StrictToolModel,
    _ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, SearchApplicationInput)
    return {"features": search_application_features(args.query)}


async def _handle_find_element(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, FindElementInput)
    res = score_and_find_elements(
        ctx.page_observation,
        args.query,
        element_type=args.element_type,
        position_region=args.position_region,
        tone_hint=args.tone_hint,
        enabled_only=args.enabled_only,
    )
    return {
        "ambiguous": res.ambiguous,
        "matches": [m.model_dump(mode="json") for m in res.matches],
    }


async def _handle_inspect_element(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, InspectElementInput)
    obs = ctx.page_observation
    if obs is not None:
        for el in obs.elements:
            if el.element_id == args.element_id:
                return {"found": True, "element": el.model_dump(mode="json")}
    return {"found": False, "element_id": args.element_id}


async def _handle_highlight_element(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, HighlightElementInput)
    obs = ctx.page_observation
    target_exists = obs is not None and any(el.element_id == args.element_id for el in obs.elements)
    if not target_exists:
        return {
            "highlighted": False,
            "reason": "Target element is not currently visible on the rendered page.",
            "element_id": args.element_id,
        }
    action = DynamicGuideAction(
        action="highlight_element",
        target_id=args.element_id,
        explanation=args.explanation,
        expected_outcome=args.expected_outcome,
        language=args.locale or ctx.preferred_language,
    )
    return {
        "highlighted": True,
        "dynamic_guide_action": action.model_dump(mode="json"),
    }


async def _handle_scroll_to_element(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, ScrollToElementInput)
    action = DynamicGuideAction(
        action="scroll_to_element",
        target_id=args.element_id,
        explanation=f"Scrolling to {args.element_id}.",
        language=ctx.preferred_language,
    )
    return {"dynamic_guide_action": action.model_dump(mode="json")}


async def _handle_get_workflow_state(
    _args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    if ctx.guidance_state is None:
        return {"status": "IDLE"}
    return ctx.guidance_state.model_dump(mode="json")


async def _handle_wait_for_user_action(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, WaitForUserActionInput)
    action = DynamicGuideAction(
        action="wait_for_user",
        target_id=args.element_id,
        explanation=args.explanation,
        expected_outcome=args.expected_outcome,
        language=args.locale or ctx.preferred_language,
    )
    return {"dynamic_guide_action": action.model_dump(mode="json")}


async def _handle_clear_highlight(
    _args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    action = DynamicGuideAction(
        action="clear_highlight",
        explanation="Cleared active highlight.",
        language=ctx.preferred_language,
    )
    return {"dynamic_guide_action": action.model_dump(mode="json")}


async def _handle_stop_guidance(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, StopGuidanceInput)
    action = DynamicGuideAction(
        action="stop",
        explanation=args.reason or "Interactive guidance stopped.",
        language=ctx.preferred_language,
    )
    return {"dynamic_guide_action": action.model_dump(mode="json")}


async def _handle_consult_navigation_agent(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, ConsultNavigationAgentInput)
    matches = score_and_find_elements(ctx.page_observation, args.goal)
    return {
        "goal": args.goal,
        "route": ctx.page_observation.route if ctx.page_observation else "/",
        "candidate_elements": [
            {"element_id": m.element_id, "label": m.label, "region": m.position_region}
            for m in matches.matches[:3]
        ],
        "feature_matches": search_application_features(args.goal)[:3],
    }


async def _handle_lookup_grievance_categories(
    args: StrictToolModel,
    _ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, CatalogLookupInput)
    matches = lookup_grievance_categories(args.query, limit=args.limit)
    return {"query": args.query, "matches": matches, "count": len(matches)}


async def _handle_lookup_grievance_catalog(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, LookupGrievanceCatalogInput)
    snapshot = load_catalog_snapshot(citizen=ctx.citizen)
    query_terms = [t for t in args.query.lower().split() if len(t) >= 2]
    cats = list(snapshot.categories)
    if query_terms:
        scored: list[tuple[int, Any]] = []
        for entry in cats:
            text = f"{entry.category_name} {entry.subcategory} {entry.department_name}".lower()
            score = sum(1 for tok in query_terms if tok in text)
            if score > 0:
                scored.append((score, entry))
        scored.sort(key=lambda item: item[0], reverse=True)
        matched_cats = [e for _, e in scored[:20]] if scored else cats[:25]
    else:
        matched_cats = cats[:35]

    return {
        "categories": [
            {
                "category_id": c.category_id,
                "category_name": c.category_name,
                "subcategory": c.subcategory,
                "department_name": c.department_name,
                "sla_days": c.sla_days,
                "default_priority": c.default_priority,
            }
            for c in matched_cats
        ],
        "jurisdictions": (
            [
                {"id": j.id, "name": j.name, "code": j.jurisdiction_code}
                for j in snapshot.jurisdictions
            ]
            if args.include_jurisdictions
            else []
        ),
    }


async def _handle_request_user_location(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, RequestUserLocationInput)
    cc = ctx.client_context
    if (
        cc
        and cc.gps_available is True
        and (cc.gps_address or (cc.gps_latitude is not None and cc.gps_longitude is not None))
    ):
        return {
            "location_status": "granted",
            "latitude": cc.gps_latitude,
            "longitude": cc.gps_longitude,
            "locality": cc.gps_address or cc.saved_locality or "",
            "taluka_name": cc.saved_taluka_name or "",
        }
    if cc and cc.gps_available is False:
        return {
            "location_status": "denied",
            "locality": "",
            "instruction": (
                "Location permission was rejected or unavailable. Remind the citizen that browser "
                "location access is required to auto-fill GPS location, and confirm that the "
                "Locality / Area field has been kept blank so they can fill it manually."
            ),
        }
    return {
        "location_status": "awaiting_user_permission",
        "requires_client_permission": True,
        "reason": args.reason,
    }


async def _handle_lookup_landmark_address(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    from app.core.config import get_settings
    from app.features.ai_support.catalog_grounding import format_dual_landmark_locality
    from app.services.geocoding_service import forward_geocode_address

    assert isinstance(args, LookupLandmarkAddressInput)
    local_label = (args.local_name or args.query).strip()
    search_q = f"{args.query.strip()} {args.taluka_hint.strip()}".strip()
    if len(search_q) < 3:
        return {
            "found": False,
            "local_name": local_label,
            "matches": [],
            "combined_locality_suggestion": local_label,
            "note": "Query too short for map lookup; keep the citizen's local name.",
        }

    try:
        resp = await asyncio.to_thread(
            forward_geocode_address,
            search_q,
            get_settings(),
            limit=3,
            language=ctx.preferred_language,
        )
        matches = [
            {
                "display_address": m.display_address,
                "locality_hint": m.locality_hint,
                "latitude": m.latitude,
                "longitude": m.longitude,
                "place_type": m.place_type,
            }
            for m in resp.results
        ]
        top_official = (
            matches[0]["locality_hint"] or matches[0]["display_address"] if matches else ""
        )
        return {
            "found": len(matches) > 0,
            "local_name": local_label,
            "matches": matches,
            "combined_locality_suggestion": format_dual_landmark_locality(
                local_label, top_official
            ),
            "note": (
                "If official map name differs from the citizen's local landmark/road name, "
                "preserve BOTH using combined_locality_suggestion so both citizen and officials "
                "recognize the exact place."
            ),
        }
    except Exception:
        return {
            "found": False,
            "local_name": local_label,
            "matches": [],
            "combined_locality_suggestion": local_label,
            "note": "Map lookup unavailable; preserve citizen's exact local landmark name.",
        }


async def _handle_inspect_session_attachments(
    args: StrictToolModel,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    assert isinstance(args, InspectSessionAttachmentsInput)
    items = list(ctx.attachments)
    if args.target_filename:
        needle = args.target_filename.strip().lower()
        items = [item for item in items if needle in item.filename.lower()]

    extracted_refs: list[str] = []
    seen_refs: set[str] = set()
    serialized: list[dict[str, Any]] = []
    attachable_filenames: list[str] = []
    rejected_files: list[dict[str, str]] = []

    for item in items:
        for ref in item.extracted_tracking_refs:
            if ref not in seen_refs:
                seen_refs.add(ref)
                extracted_refs.append(ref)
        if item.attachable_to_form:
            attachable_filenames.append(item.filename)
        elif item.error_reason:
            rejected_files.append({"filename": item.filename, "reason": item.error_reason})

        entry: dict[str, Any] = {
            "attachment_id": item.attachment_id,
            "filename": item.filename,
            "mime_type": item.mime_type,
            "file_kind": item.file_kind,
            "analysis_status": item.analysis_status,
            "attachment_purpose": item.attachment_purpose,
            "attachable_to_form": item.attachable_to_form,
            "extracted_tracking_refs": item.extracted_tracking_refs,
            "summary_text": item.summary_text,
            "suspected_category": item.suspected_category,
            "suspected_severity": item.suspected_severity,
            "error_reason": item.error_reason,
        }
        if args.include_text_excerpt and item.extracted_text_excerpt:
            entry["extracted_text_excerpt"] = item.extracted_text_excerpt[:1000]
        serialized.append(entry)

    return {
        "count": len(serialized),
        "attachments": serialized,
        "extracted_tracking_refs": extracted_refs,
        "attachable_filenames": attachable_filenames,
        "rejected_files": rejected_files,
    }
