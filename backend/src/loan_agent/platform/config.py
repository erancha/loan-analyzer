"""Process settings read from the environment and the settings files, validated at startup."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, PositiveInt, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from loan_agent.adapters.google_tokens import GOOGLE_ISSUER, GOOGLE_JWKS_URL

SUPPORTED_PROVIDERS = ("anthropic", "openai", "xai")

SETTINGS_FILES = (
    "scripts/lib/stack-params.sh",
    "scripts/lib/params.sh",
    "scripts/lib/secrets.sh",
)
"""The stack's settings files, relative to the repo root; a later file wins over an earlier one.
Each holds plain export KEY="value" lines, which the scripts source and this loader parses."""


class Settings(BaseSettings):
    """A blank variable counts as unset, so a blank required key fails and a blank optional key
    keeps its default. SETTINGS_FILES are read from the working directory, so the agent started
    from the repo root reads the files it shares with the engine and the scripts; a missing file
    is skipped, and the engine's own keys are ignored here."""

    model_config = SettingsConfigDict(
        env_file=SETTINGS_FILES, extra="ignore", frozen=True, env_ignore_empty=True
    )

    database_url: SecretStr
    """SQLAlchemy form: postgresql+psycopg://user:password@host:port/database."""
    llm_model: str
    """provider:model, for a provider in SUPPORTED_PROVIDERS."""
    llm_api_key: SecretStr
    llm_follow_up_effort: Literal["none", "minimal", "low", "medium", "high"] | None = None
    """How long an OpenAI or xAI reasoning model thinks on the calls that act on tool results
    rather than read the person's message, every call after a turn's first; the provider's
    default when unset. A turn's first call, which reads what the person wrote, keeps the
    default."""
    llm_retry_model: str | None = None
    """provider:model of the model the retry phrase switches a turn to, of llm_model's provider,
    since it calls with the same llm_api_key."""
    admin_emails: str = ""
    """The comma-separated emails of the admins: the people whose retry phrase reruns their
    previous message on llm_retry_model, and who may enter the average margin on mortgage prime
    tracks. For everyone else the phrase is an ordinary message and the form does not exist."""
    admin_reminders: bool = False
    """True where the agent emails the admins the reminder to enter the month's average margin
    on mortgage prime tracks: production alone, so no second stack sends a copy. It takes
    effect once admin_emails names an admin, and then needs the four smtp_ settings."""
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_user: str | None = None
    """The account the reminders are sent from, and signed in to smtp_host with."""
    smtp_pass: SecretStr | None = None
    google_client_id: str
    """The OAuth client of the page's Sign in with Google button; the audience every token must
    name."""
    auth_issuer: str = GOOGLE_ISSUER
    auth_jwks_url: str = GOOGLE_JWKS_URL
    auth_public_key_file: Path | None = None
    """Test only: a PEM public key that verifies tokens instead of the issuer's published keys,
    so a test signs its own tokens and never reaches Google."""
    engine_url: str
    """The engine's MCP endpoint, path included (e.g. http://engine:8020/mcp)."""
    engine_bearer_token: SecretStr
    """The engine's own ENGINE_BEARER_TOKEN, presented on every engine call."""
    agent_turn_limit: int = Field(default=20, gt=0)
    """Messages the model answers that a person may send, across all their checks, in any rolling
    window of agent_turn_window_hours."""
    agent_turn_limit_overrides: dict[str, PositiveInt] = Field(default_factory=dict)
    """Key: a person's email, lowercase. Value: the limit that replaces agent_turn_limit for
    them."""
    agent_turn_window_hours: int = Field(default=24, gt=0)
    agent_log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "WARNING"
    agent_https_only: bool = False
    """True where people reach the agent only over HTTPS that ends before it (a CDN or proxy
    forwarding plain HTTP), so the sign-in cookie is marked Secure although the agent sees an
    http request."""
    agent_metrics_port: int | None = None
    """The port the request metrics are served on for Prometheus (platform/telemetry.py); unset,
    they are recorded but not served."""
    agent_frontend_dist: Path | None = None
    """The built page to serve at /, mounted after the API routes; unset when only the API runs
    (tests, a Vite dev server in front)."""

    @field_validator("agent_turn_limit_overrides")
    @classmethod
    def _require_lowercase_emails(cls, overrides: dict[str, int]) -> dict[str, int]:
        mixed = [email for email in overrides if email != email.lower()]
        if mixed:
            raise ValueError(f"AGENT_TURN_LIMIT_OVERRIDES keys must be lowercase: {mixed}")
        return overrides

    @property
    def admin_email_set(self) -> frozenset[str]:
        """admin_emails as lowercase addresses."""
        return frozenset(
            part.strip().lower() for part in self.admin_emails.split(",") if part.strip()
        )

    @property
    def sends_reminders(self) -> bool:
        return self.admin_reminders and bool(self.admin_email_set)

    @model_validator(mode="after")
    def _require_mail_account_for_reminders(self) -> Self:
        if self.sends_reminders:
            blank = [
                name.upper()
                for name in ("smtp_host", "smtp_port", "smtp_user", "smtp_pass")
                if getattr(self, name) is None
            ]
            if blank:
                raise ValueError(f"ADMIN_REMINDERS with ADMIN_EMAILS needs {', '.join(blank)}")
        return self

    @model_validator(mode="after")
    def _require_supported_model(self) -> Self:
        provider = _provider_of("LLM_MODEL", self.llm_model)
        if (
            self.llm_retry_model is not None
            and _provider_of("LLM_RETRY_MODEL", self.llm_retry_model) != provider
        ):
            raise ValueError(
                f"LLM_RETRY_MODEL={self.llm_retry_model!r} must be of LLM_MODEL's provider "
                f"{provider!r}, since it calls with the same LLM_API_KEY"
            )
        return self


def _provider_of(key: str, spec: str) -> str:
    provider, separator, model = spec.partition(":")
    if not separator or not model:
        raise ValueError(f"{key}={spec!r} must be provider:model")
    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError(
            f"{key} provider {provider!r} is not one of {', '.join(SUPPORTED_PROVIDERS)}"
        )
    return provider


@lru_cache
def get_settings() -> Settings:
    # Required fields come from the environment, which mypy cannot see.
    return Settings()  # type: ignore[call-arg]
