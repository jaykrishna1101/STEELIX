"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_CORS_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
_DEFAULT_EVIDENCE_MIME_TYPES = [
    "image/jpeg",
    "image/png",
    "image/webp",
    "application/pdf",
]


def _parse_string_list(value: Any, default: list[str], field_label: str) -> list[str]:
    if value is None or value == "":
        return list(default)
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("["):
            import json

            parsed = json.loads(stripped)
            return [str(item).strip() for item in parsed if str(item).strip()]
        return [item.strip() for item in stripped.split(",") if item.strip()]
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    raise ValueError(f"{field_label} must be a list or comma-separated string")


class Settings(BaseSettings):
    """Runtime configuration for the HackFusion backend service."""

    model_config = SettingsConfigDict(
        env_file=(_REPO_ROOT / ".env", Path(".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "hackfusion-api"
    app_version: str = "0.1.0"
    app_env: str = "development"
    app_log_level: str = "INFO"

    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: Annotated[list[str], NoDecode] = _DEFAULT_CORS_ORIGINS

    # Authoritative deployment geographic metadata (derived district/state scope)
    deployment_district_name: str = "Nagpur"
    deployment_state_name: str = "Maharashtra"

    # Hosted Supabase & database separation (POC-01 / M1)
    supabase_project_ref: str | None = None
    supabase_url: str | None = None
    supabase_publishable_key: str | None = None
    supabase_secret_key: str | None = None
    # Privileged migration/import connection ONLY; never use for citizen/officer queries
    supabase_migration_database_url: str | None = None
    # Restricted runtime connection role (NOSUPERUSER, NOBYPASSRLS)
    database_url: str | None = None

    # C1 Evidence Storage settings (private Supabase Storage bucket)
    evidence_storage_bucket: str = "Greviance_uploads"
    evidence_max_file_size_mb: int = 10
    evidence_allowed_mime_types: Annotated[list[str], NoDecode] = _DEFAULT_EVIDENCE_MIME_TYPES
    evidence_signed_url_ttl_seconds: int = 60
    evidence_max_files_per_grievance: int = 5

    # Phase 4R Resolution & Dispute Lifecycle Evidence Settings
    # Keep complaint evidence rules separate; video remains explicitly gated until
    # a dedicated private media bucket & server-side metadata sanitizer (ffmpeg) exist.
    lifecycle_evidence_max_files_per_attempt: int = 5
    dispute_evidence_max_files_per_dispute: int = 3
    resolution_image_max_file_size_mb: int = 10
    resolution_image_max_dimension_px: int = 8000
    resolution_video_evidence_enabled: bool = False
    resolution_video_max_file_size_mb: int = 25
    resolution_video_max_duration_seconds: int = 60
    lifecycle_staging_ttl_hours: int = 24

    # G6/G7 Geographical Heatmap & Area Drawing configuration
    heatmap_min_cell_threshold: int = 2
    heatmap_grid_size_deg: float = 0.005
    cross_citizen_heatmap_enabled: bool = False
    area_search_max_vertices: int = 100
    area_search_max_area_sq_km: float = 250.0

    # I2 Geocoding provider abstraction & Nominatim usage-policy controls
    geocoding_provider: str = "nominatim"
    geocoding_nominatim_base_url: str = "https://nominatim.openstreetmap.org"
    geocoding_user_agent: str = (
        "LokSuno-Citizen-Portal/1.0 (+https://github.com/Ombhurke/Hack_fusion_4)"
    )
    geocoding_contact_email: str = "grievance-ops@loksuno.example"
    geocoding_timeout_seconds: float = 8.0
    geocoding_min_interval_seconds: float = 1.0
    geocoding_cache_ttl_seconds: int = 86400
    geocoding_cache_max_entries: int = 512

    # P7 / P4 Public Transparency & Disclosure Governance
    p4_anonymisation_enabled: bool = False
    allow_public_synthetic_demo: bool = False
    public_min_cell_threshold: int = 5
    public_max_date_range_days: int = 366
    public_max_filter_dimensions: int = 2

    # I6 / P6 Public Grievance API & Rate Limiting
    p6_public_record_disclosure_enabled: bool = False
    public_rate_limiter_backend: str = "unavailable"
    public_rate_limit_requests_per_minute: int = 30
    public_grievance_max_page_size: int = 25
    public_grievance_max_page: int = 40
    trust_proxy_headers: bool = False

    # I5 Authorised Report Export Service
    p6_export_policy_enabled: bool = False
    report_export_max_rows: int = 5000
    report_export_max_bytes: int = 5 * 1024 * 1024
    report_export_ttl_seconds: int = 300
    report_export_max_date_range_days: int = 366

    # B01 Case Intelligence & Department AI Model Runtimes
    llm_provider: str = ""
    llm_api_key: str | None = None
    llm_model: str = "gemini-2.5-flash"
    llm_timeout_seconds: float = 15.0
    llm_max_retries: int = 2
    gemini_api_key: str | None = None
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: str | None = None
    local_vllm_base_url: str | None = None
    speech_provider: str = ""
    speech_api_key: str | None = None
    workflow_worker_min_job_interval_seconds: float = 0.0
    enable_deterministic_intake_fast_path: bool = False

    # Phase 5 Department Gmail OAuth & Mailbox Integration
    gmail_oauth_client_id: str | None = None
    gmail_oauth_client_secret: str | None = None
    gmail_oauth_redirect_uri: str | None = None
    gmail_pubsub_topic: str | None = None
    gmail_pubsub_verification_token: str | None = None
    department_secret_master_key: str | None = None
    department_email_send_budget_bytes: int = 10 * 1024 * 1024
    department_email_claim_ttl_hours: int = 72
    mailbox_full_sync_max_messages: int = 500

    # I3 Outbound Notification SMTP Transport
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_use_tls: bool = True
    smtp_timeout_seconds: float = 10.0

    # Phase 6 Department Knowledge RAG & Related-Incident Matching
    embedding_provider: str = ""
    embedding_api_key: str | None = None
    embedding_model: str = "gemini-embedding-001"
    embedding_version: str = "v1beta"
    embedding_dimensions: int = 768
    embedding_timeout_seconds: float = 12.0
    enable_cnn_image_similarity: bool = False
    image_embedding_provider: str = ""
    image_embedding_model: str = ""

    # Olostep Web Data Infrastructure (live municipal URL scraping & civic web answers)
    olostep_api_key: str | None = None
    olostep_base_url: str = "https://api.olostep.com/v1"
    olostep_timeout_seconds: float = 60.0

    # LangSmith Observability & Agent Tracing (server-side only; PII-redacted)
    langsmith_tracing: bool = False
    langsmith_api_key: str | None = None
    langsmith_project: str = "civicresolve-nagpur"
    langsmith_endpoint: str = "https://api.smith.langchain.com"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        return _parse_string_list(value, _DEFAULT_CORS_ORIGINS, "cors_origins")

    @field_validator("evidence_allowed_mime_types", mode="before")
    @classmethod
    def _parse_evidence_mimes(cls, value: Any) -> list[str]:
        return [
            item.lower()
            for item in _parse_string_list(
                value, _DEFAULT_EVIDENCE_MIME_TYPES, "evidence_allowed_mime_types"
            )
        ]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
