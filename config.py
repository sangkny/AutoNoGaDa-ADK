"""AutoNoGaDa ADK — 설정 (shared-libraries + LM Studio)."""
from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    service_name: str = "autonogada-adk"
    version: str = "0.1.0"
    environment: str = "development"

    database_url: str = (
        "postgresql+asyncpg://dev:dev@postgres:5432/mediiot"
    )
    redis_url: str = "redis://redis:6379/0"

    llm_provider: str = "local"

    git_repo_path: str = Field(
        default="/app",
        validation_alias=AliasChoices("GIT_REPO_PATH", "git_repo_path"),
    )
    git_generated_prefix: str = Field(default="generated/snippets")

    git_author_name: str = Field(
        default="AutoNoGaDa CI",
        validation_alias=AliasChoices("GIT_AUTHOR_NAME", "git_author_name"),
    )
    git_author_email: str = Field(
        default="autonogada@localhost",
        validation_alias=AliasChoices("GIT_AUTHOR_EMAIL", "git_author_email"),
    )
    git_committer_name: str = Field(
        default="",
        validation_alias=AliasChoices("GIT_COMMITTER_NAME", "git_committer_name"),
    )
    git_committer_email: str = Field(
        default="",
        validation_alias=AliasChoices("GIT_COMMITTER_EMAIL", "git_committer_email"),
    )
    git_default_remote: str = Field(default="origin")

    # Phase 2 W4 — 폴리glot 구문 검증 (TypeScript/Rust 등)
    code_sandbox_url: str = Field(
        default="",
        validation_alias=AliasChoices(
            "CODE_SANDBOX_URL",
            "code_sandbox_url",
        ),
        description="http://code-sandbox:8010 형식 — 비우면 TS/Rust는 sandbox 없이 패스 불가 처리",
    )

    monthly_budget_usd: float = Field(
        default=10_000.0,
        validation_alias=AliasChoices("MONTHLY_BUDGET_USD", "monthly_budget_usd"),
        description="Cost 요약·경고용 월간 예산(USD)",
    )

    # Track B review — read-only; never mutate os.environ from review_code.
    # Operators set these in compose / .env.local. Empty review_model = use
    # provider HEAVY as configured (LOCAL_HEAVY_MODEL); do not force 26b.
    review_response_max_tokens: int = Field(
        default=1024,
        ge=64,
        validation_alias=AliasChoices(
            "REVIEWER_RESPONSE_MAX_TOKENS",
            "ADK_REVIEW_MAX_TOKENS",
            "review_response_max_tokens",
        ),
        description=(
            "Max tokens for POST /pipeline/review LLM completions. "
            "Applied via dual LM Studio caller and ReviewerAgent chat wrapper. "
            "E4B needs ≥512 so reasoning does not consume the whole budget."
        ),
    )
    review_call_timeout_ms: int = Field(
        default=90_000,
        ge=5_000,
        validation_alias=AliasChoices(
            "ADK_REVIEW_CALL_TIMEOUT_MS",
            "review_call_timeout_ms",
        ),
        description="Per-call deadline for each review LM Studio request (ms).",
    )
    review_model: str = Field(
        default="google/gemma-4-e4b",
        validation_alias=AliasChoices(
            "ADK_REVIEW_MODEL",
            "REVIEW_MODEL",
            "review_model",
        ),
        description=(
            "Exact LM Studio model id for /pipeline/review and /correct. "
            "Default google/gemma-4-e4b (E4B only — A4B forbidden on this path)."
        ),
    )
    correct_max_latency_ms: int = Field(
        default=180_000,
        ge=5_000,
        validation_alias=AliasChoices(
            "ADK_CORRECT_MAX_LATENCY_MS",
            "correct_max_latency_ms",
        ),
        description="Wall-clock budget for POST /pipeline/correct (ms).",
    )
    correct_max_tokens_estimated: int = Field(
        default=50_000,
        ge=1_000,
        validation_alias=AliasChoices(
            "ADK_CORRECT_MAX_TOKENS",
            "correct_max_tokens_estimated",
        ),
        description="Legacy cumulative token budget (reviewer+fixer combined).",
    )
    correct_max_reviewer_tokens: int = Field(
        default=30_000,
        ge=500,
        validation_alias=AliasChoices(
            "ADK_CORRECT_MAX_REVIEWER_TOKENS",
            "correct_max_reviewer_tokens",
        ),
        description="Cumulative reviewer token budget inside /correct.",
    )
    correct_max_fixer_tokens: int = Field(
        default=20_000,
        ge=500,
        validation_alias=AliasChoices(
            "ADK_CORRECT_MAX_FIXER_TOKENS",
            "correct_max_fixer_tokens",
        ),
        description="Cumulative fixer token budget inside /correct.",
    )

    # Credit-aware multi-provider routing (reuses shared-libraries providers).
    routing_policy: str = Field(
        default="CREDIT_FIRST",
        validation_alias=AliasChoices(
            "ADK_ROUTING_POLICY",
            "routing_policy",
        ),
        description=(
            "LOCAL_ONLY | CREDIT_FIRST | QUALITY_FIRST | CONSENSUS. "
            "CREDIT_FIRST prefers confirmed commercial capacity, then local E4B. "
            "No auto-purchase."
        ),
    )
    review_allow_external: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "ADK_REVIEW_ALLOW_EXTERNAL",
            "review_allow_external",
        ),
        description=(
            "When true, review may use OpenAI/Gemini under policy + free allowance. "
            "Default false — confidential/clinical must not leave local without auth."
        ),
    )
    openai_allow_paid: bool = Field(
        default=False,
        validation_alias=AliasChoices("ADK_OPENAI_ALLOW_PAID", "openai_allow_paid"),
    )
    google_allow_paid: bool = Field(
        default=False,
        validation_alias=AliasChoices("ADK_GOOGLE_ALLOW_PAID", "google_allow_paid"),
    )
    auto_recovery_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "ADK_AUTO_RECOVERY_ENABLED",
            "auto_recovery_enabled",
        ),
    )
    max_retries: int = Field(
        default=2,
        ge=0,
        le=5,
        validation_alias=AliasChoices("ADK_MAX_RETRIES", "max_retries"),
    )
    recovery_check_interval_seconds: int = Field(
        default=60,
        ge=5,
        validation_alias=AliasChoices(
            "ADK_RECOVERY_CHECK_INTERVAL_SECONDS",
            "recovery_check_interval_seconds",
        ),
    )
    require_confirmed_credit: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "ADK_REQUIRE_CONFIRMED_CREDIT",
            "require_confirmed_credit",
        ),
        description="Block commercial use when balance_source is UNKNOWN/MANUAL_CHECK.",
    )
    allow_unknown_credit: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "ADK_ALLOW_UNKNOWN_CREDIT",
            "allow_unknown_credit",
        ),
    )
    auto_topup_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "ADK_AUTO_TOPUP_ENABLED",
            "auto_topup_enabled",
        ),
        description="Always forced false at bootstrap — no auto purchase.",
    )
    max_unapproved_spend_usd: float = Field(
        default=0.0,
        ge=0.0,
        validation_alias=AliasChoices(
            "ADK_MAX_UNAPPROVED_SPEND_USD",
            "max_unapproved_spend_usd",
        ),
    )
    idempotency_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "ADK_IDEMPOTENCY_ENABLED",
            "idempotency_enabled",
        ),
    )
    confidential_external_allowed: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "ADK_CONFIDENTIAL_EXTERNAL_ALLOWED",
            "confidential_external_allowed",
        ),
    )
    log_api_keys: bool = Field(
        default=False,
        validation_alias=AliasChoices("ADK_LOG_API_KEYS", "log_api_keys"),
    )
    log_sensitive_payloads: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "ADK_LOG_SENSITIVE_PAYLOADS",
            "log_sensitive_payloads",
        ),
    )
    # Google Custom Search — separate from Gemini LLM quota
    google_search_api_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "GOOGLE_SEARCH_API_KEY",
            "google_search_api_key",
        ),
        description="CSE key — never logged; separate quota from Gemini.",
    )
    google_search_engine_id: str = Field(
        default="",
        validation_alias=AliasChoices(
            "GOOGLE_SEARCH_ENGINE_ID",
            "google_search_engine_id",
        ),
    )
    google_cse_daily_limit: int = Field(
        default=100,
        ge=0,
        validation_alias=AliasChoices(
            "ADK_GOOGLE_CSE_DAILY_LIMIT",
            "GOOGLE_CSE_DAILY_LIMIT",
            "google_cse_daily_limit",
        ),
    )
    google_cse_spend_cap_usd: float = Field(
        default=0.0,
        ge=0.0,
        validation_alias=AliasChoices(
            "ADK_GOOGLE_CSE_SPEND_CAP_USD",
            "google_cse_spend_cap_usd",
        ),
        description="Paid CSE ceiling; 0 = free-tier only.",
    )
    # Local E4B / A4B resource gates (A4B never auto-loads under memory pressure)
    local_llm_enable_heavy: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "LOCAL_LLM_ENABLE_HEAVY",
            "local_llm_enable_heavy",
        ),
    )
    local_llm_auto_load_heavy: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "LOCAL_LLM_AUTO_LOAD_HEAVY",
            "local_llm_auto_load_heavy",
        ),
        description="Must remain false under memory pressure — no automatic A4B.",
    )
    local_llm_max_concurrent: int = Field(
        default=1,
        ge=1,
        le=4,
        validation_alias=AliasChoices(
            "LOCAL_LLM_MAX_CONCURRENT",
            "local_llm_max_concurrent",
        ),
    )
    local_llm_review_context_tokens: int | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "LOCAL_LLM_REVIEW_CONTEXT_TOKENS",
            "local_llm_review_context_tokens",
        ),
        description=(
            "Fallback review context length when LM Studio does not report "
            "loaded_context_length. Leave unset to avoid guessing."
        ),
    )
    local_llm_review_token_estimate_scale: float = Field(
        default=1.0,
        ge=0.5,
        le=3.0,
        validation_alias=AliasChoices(
            "LOCAL_LLM_REVIEW_TOKEN_ESTIMATE_SCALE",
            "local_llm_review_token_estimate_scale",
        ),
        description=(
            "Multiplier for the review token estimator (1.0 = uncalibrated). "
            "Measured est/actual vs LM Studio prompt_tokens is 1.0-1.38x, so the "
            "default is unchanged; change only with new measurements "
            "(scripts/measure_token_estimate.py)."
        ),
    )

    @property
    def is_development(self) -> bool:
        return self.environment.lower() in ("dev", "development", "local")


@lru_cache
def get_settings() -> Settings:
    return Settings()
