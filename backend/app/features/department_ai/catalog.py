"""Allowlisted models, capabilities, and domain tools for department AI employees.

Tool names reuse `app.features.ai_case.contracts.CaseDomainToolName` alongside
scoped department operational actions so configuration and execution layers share
a single registered catalog without parallel tool definitions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.features.ai_case.contracts import CaseDomainToolName

ModelProviderId = Literal[
    "google_gemini",
    "openai_compatible",
    "anthropic",
    "local_vllm",
]

CapabilityId = Literal[
    "grievance_triage",
    "policy_lookup",
    "evidence_review",
    "communication_drafting",
    "sla_monitoring",
    "escalation_routing",
    "knowledge_retrieval",
    "external_connector_read",
]


@dataclass(frozen=True, slots=True)
class ProviderCatalogEntry:
    provider_id: ModelProviderId
    display_name: str
    supported_models: tuple[str, ...]
    allows_custom_model_id: bool = False


@dataclass(frozen=True, slots=True)
class CapabilityCatalogEntry:
    capability_id: CapabilityId
    label: str
    description: str


@dataclass(frozen=True, slots=True)
class ToolCatalogEntry:
    tool_name: str
    display_name: str
    category: Literal["read", "propose", "communication", "escalation"]
    risk_tier: Literal["low", "medium", "high"]
    requires_human_approval: bool
    supports_scope_patterns: bool
    description: str
    is_read_only: bool = True


PROVIDER_CATALOG: dict[ModelProviderId, ProviderCatalogEntry] = {
    "google_gemini": ProviderCatalogEntry(
        provider_id="google_gemini",
        display_name="Google Gemini",
        supported_models=(
            "gemini-3.5-flash-lite",
            "gemini-2.5-flash",
            "gemini-2.5-pro",
            "gemini-2.0-flash",
        ),
        allows_custom_model_id=True,
    ),
    "openai_compatible": ProviderCatalogEntry(
        provider_id="openai_compatible",
        display_name="OpenAI / Compatible Endpoint",
        supported_models=(
            "gpt-4o-mini",
            "gpt-4o",
            "gpt-4.1-mini",
        ),
        allows_custom_model_id=True,
    ),
    "anthropic": ProviderCatalogEntry(
        provider_id="anthropic",
        display_name="Anthropic Claude",
        supported_models=(
            "claude-sonnet-4-20250514",
            "claude-3-5-haiku-20241022",
        ),
        allows_custom_model_id=True,
    ),
    "local_vllm": ProviderCatalogEntry(
        provider_id="local_vllm",
        display_name="Local / Private vLLM",
        supported_models=(
            "qwen2.5-14b-instruct",
            "llama-3.1-8b-instruct",
        ),
        allows_custom_model_id=True,
    ),
}

CAPABILITY_CATALOG: dict[CapabilityId, CapabilityCatalogEntry] = {
    "grievance_triage": CapabilityCatalogEntry(
        capability_id="grievance_triage",
        label="Grievance Triage & Summary",
        description="Inspect grievance submissions and propose triage metadata.",
    ),
    "policy_lookup": CapabilityCatalogEntry(
        capability_id="policy_lookup",
        label="Department Policy Lookup",
        description="Retrieve SLA rules, civic circulars, and department routing guidelines.",
    ),
    "evidence_review": CapabilityCatalogEntry(
        capability_id="evidence_review",
        label="Evidence & Attachment Review",
        description="Inspect structured grievance metadata and permitted case references.",
    ),
    "communication_drafting": CapabilityCatalogEntry(
        capability_id="communication_drafting",
        label="Citizen Update Drafting",
        description="Prepare citizen-facing status or clarification drafts for officer approval.",
    ),
    "sla_monitoring": CapabilityCatalogEntry(
        capability_id="sla_monitoring",
        label="SLA Breach Monitoring",
        description="Track department SLA timers and recommend escalation before deadlines lapse.",
    ),
    "escalation_routing": CapabilityCatalogEntry(
        capability_id="escalation_routing",
        label="Cross-Unit Escalation Proposals",
        description="Recommend supervisor escalation without bypassing department authority.",
    ),
    "knowledge_retrieval": CapabilityCatalogEntry(
        capability_id="knowledge_retrieval",
        label="Department Knowledge Base",
        description="Query configured department knowledge references when verified.",
    ),
    "external_connector_read": CapabilityCatalogEntry(
        capability_id="external_connector_read",
        label="Verified External Connector Reads",
        description="Read approved external connector metadata only after health verification.",
    ),
}

TOOL_CATALOG: dict[str, ToolCatalogEntry] = {
    "case.get": ToolCatalogEntry(
        tool_name="case.get",
        display_name="Get Grievance Record",
        category="read",
        risk_tier="low",
        requires_human_approval=False,
        supports_scope_patterns=True,
        description="Read scoped grievance metadata within the employee's department.",
    ),
    "case.search": ToolCatalogEntry(
        tool_name="case.search",
        display_name="Search Department Grievances",
        category="read",
        risk_tier="low",
        requires_human_approval=False,
        supports_scope_patterns=True,
        description="Search department grievances matching jurisdiction and category filters.",
    ),
    CaseDomainToolName.COPILOT_RETRIEVE_SOP.value: ToolCatalogEntry(
        tool_name=CaseDomainToolName.COPILOT_RETRIEVE_SOP.value,
        display_name="Retrieve Policy & SOP Rules",
        category="read",
        risk_tier="low",
        requires_human_approval=False,
        supports_scope_patterns=True,
        description="Retrieve platform and department SLA policies and SOP circulars.",
    ),
    CaseDomainToolName.COPILOT_SUMMARISE_CASE.value: ToolCatalogEntry(
        tool_name=CaseDomainToolName.COPILOT_SUMMARISE_CASE.value,
        display_name="Summarize Case History",
        category="read",
        risk_tier="low",
        requires_human_approval=False,
        supports_scope_patterns=False,
        description="Synthesize timeline and open citizen requests for staff review.",
    ),
    CaseDomainToolName.ANALYSE_EVIDENCE.value: ToolCatalogEntry(
        tool_name=CaseDomainToolName.ANALYSE_EVIDENCE.value,
        display_name="Analyze Case Evidence",
        category="read",
        risk_tier="medium",
        requires_human_approval=False,
        supports_scope_patterns=True,
        description="Analyze non-redacted evidence metadata within authorized scope.",
    ),
    CaseDomainToolName.RECOMMEND_TRIAGE.value: ToolCatalogEntry(
        tool_name=CaseDomainToolName.RECOMMEND_TRIAGE.value,
        display_name="Propose Classification & Triage",
        category="propose",
        risk_tier="medium",
        requires_human_approval=False,
        supports_scope_patterns=True,
        description="Propose category or priority refinement without mutating live records.",
    ),
    CaseDomainToolName.DETECT_RELATED_INCIDENTS.value: ToolCatalogEntry(
        tool_name=CaseDomainToolName.DETECT_RELATED_INCIDENTS.value,
        display_name="Detect Related Incidents",
        category="propose",
        risk_tier="medium",
        requires_human_approval=False,
        supports_scope_patterns=True,
        description="Detect nearby duplicate grievances for supervisor confirmation.",
    ),
    CaseDomainToolName.EVALUATE_SLA_FOLLOWUP.value: ToolCatalogEntry(
        tool_name=CaseDomainToolName.EVALUATE_SLA_FOLLOWUP.value,
        display_name="Inspect SLA Follow-up",
        category="read",
        risk_tier="low",
        requires_human_approval=False,
        supports_scope_patterns=True,
        description="Inspect remaining SLA budget and escalation thresholds.",
    ),
    CaseDomainToolName.VERIFY_RESOLUTION.value: ToolCatalogEntry(
        tool_name=CaseDomainToolName.VERIFY_RESOLUTION.value,
        display_name="Verify Resolution Readiness",
        category="propose",
        risk_tier="medium",
        requires_human_approval=True,
        supports_scope_patterns=True,
        description="Review closure readiness against department evidence requirements.",
        is_read_only=False,
    ),
    CaseDomainToolName.COPILOT_DRAFT_REPLY.value: ToolCatalogEntry(
        tool_name=CaseDomainToolName.COPILOT_DRAFT_REPLY.value,
        display_name="Draft Citizen Reply",
        category="communication",
        risk_tier="high",
        requires_human_approval=True,
        supports_scope_patterns=True,
        description="Compose citizen response drafts; dispatch requires human approval.",
        is_read_only=False,
    ),
    "assignment.propose": ToolCatalogEntry(
        tool_name="assignment.propose",
        display_name="Propose Officer Assignment",
        category="propose",
        risk_tier="high",
        requires_human_approval=True,
        supports_scope_patterns=True,
        description="Recommend officer routing within jurisdiction for approval.",
        is_read_only=False,
    ),
    "status.propose": ToolCatalogEntry(
        tool_name="status.propose",
        display_name="Propose Status Transition",
        category="propose",
        risk_tier="high",
        requires_human_approval=True,
        supports_scope_patterns=True,
        description="Recommend workflow status changes; never auto-closes sensitive cases.",
        is_read_only=False,
    ),
    "supervisor.delegate": ToolCatalogEntry(
        tool_name="supervisor.delegate",
        display_name="Escalate to Supervisor",
        category="escalation",
        risk_tier="medium",
        requires_human_approval=False,
        supports_scope_patterns=False,
        description="Flag blocked or cross-department cases for supervisor intervention.",
        is_read_only=False,
    ),
    "knowledge.retrieve": ToolCatalogEntry(
        tool_name="knowledge.retrieve",
        display_name="Search Department Knowledge Base",
        category="read",
        risk_tier="low",
        requires_human_approval=False,
        supports_scope_patterns=True,
        description=(
            "Retrieve ACL-filtered, versioned department procedures and policies with citations."
        ),
        is_read_only=True,
    ),
    "incident.propose_link": ToolCatalogEntry(
        tool_name="incident.propose_link",
        display_name="Propose Incident Cluster Link",
        category="propose",
        risk_tier="medium",
        requires_human_approval=True,
        supports_scope_patterns=True,
        description=(
            "Stage a suggested incident link between related grievances for human review without "
            "merging cases."
        ),
        is_read_only=False,
    ),
    "email.search": ToolCatalogEntry(
        tool_name="email.search",
        display_name="Search & List Department Emails (Read-Only)",
        category="read",
        risk_tier="low",
        requires_human_approval=False,
        supports_scope_patterns=False,
        description=(
            "Read-only listing and keyword search across inbound department emails "
            "(connected Gmail inbox and synced intake queue)."
        ),
        is_read_only=True,
    ),
    "email.get": ToolCatalogEntry(
        tool_name="email.get",
        display_name="Read Department Email Details (Read-Only)",
        category="read",
        risk_tier="low",
        requires_human_approval=False,
        supports_scope_patterns=False,
        description=(
            "Read-only retrieval of one department email's sanitized subject, sender, and "
            "excerpt by email ID or intake ID."
        ),
        is_read_only=True,
    ),
}
