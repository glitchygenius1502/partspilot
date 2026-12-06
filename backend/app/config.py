"""Runtime configuration, loaded from environment variables and backend/.env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server. Loopback by default; a deployment overrides PP_HOST inside its container.
    host: str = Field(default="127.0.0.1", alias="PP_HOST")
    port: int = Field(default=8000, alias="PP_PORT")
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default=["http://localhost:5173", "http://127.0.0.1:5173"], alias="PP_CORS_ORIGINS"
    )

    # Session tokens: signed so a client can't forge another session's id or persona.
    # Not user authentication: the demo is public and holds synthetic data only.
    session_secret: SecretStr = Field(default=SecretStr(""), alias="PP_SESSION_SECRET")
    # On Render, the service's own public address (https://<name>.onrender.com). It joins the
    # allowed origins, so the deployed page, its live socket and MCP work without hand-editing.
    render_external_url: str = Field(default="", alias="RENDER_EXTERNAL_URL")
    # A sandbox is evicted after this much inactivity (sliding window)...
    session_ttl_minutes: int = Field(default=30, alias="PP_SESSION_TTL_MINUTES")
    # ...while its token stays valid long enough for any demo, so active users are never kicked out.
    session_token_hours: int = Field(default=12, alias="PP_SESSION_TOKEN_HOURS")
    max_sessions: int = Field(default=50, alias="PP_MAX_SESSIONS")

    # LLM (Gemini). Comma-separated fallback chain, tried in order.
    gemini_api_key: SecretStr = Field(default=SecretStr(""), alias="GEMINI_API_KEY")
    llm_models: Annotated[list[str], NoDecode] = Field(
        default=["gemini-4-hydrogen", "gemini-3.5-flash-lite"], alias="PP_LLM_MODELS"
    )
    live_model: str = Field(default="gemini-3.8-live", alias="PP_LIVE_MODEL")
    # Extra host[:port] values the MCP endpoint answers to (DNS-rebinding protection), e.g. a deploy domain.
    mcp_hosts: Annotated[list[str], NoDecode] = Field(default_factory=list, alias="PP_MCP_HOSTS")
    llm_attempt_timeout_s: float = Field(default=8.0, alias="PP_LLM_ATTEMPT_TIMEOUT_S")
    # Reproducible re-plans (tests, CI, recorded demos): one search worker and a work budget
    # instead of a wall-clock one, so every machine finds the same plan.
    solver_deterministic: bool = Field(default=False, alias="PP_SOLVER_DETERMINISTIC")
    # The Dispatcher agent listens to each session's live stream and re-plans on its own. Tests turn
    # the background loop off (timing-free) and drive the dispatcher's looks directly.
    dispatcher_live: bool = Field(default=True, alias="PP_DISPATCHER_LIVE")
    # Starting a demo session (the one anonymous write) is rate-limited: per client and in total, a minute.
    session_rate_per_client: int = Field(default=12, alias="PP_SESSION_RATE_PER_CLIENT")
    session_rate_total: int = Field(default=240, alias="PP_SESSION_RATE_TOTAL")
    # The packaged app serves the built frontend itself (with a strict CSP); unset in development.
    static_dir: str | None = Field(default=None, alias="PP_STATIC_DIR")

    @field_validator("cors_origins", "llm_models", "mcp_hosts", mode="before")
    @classmethod
    def _split_csv(cls, value: Any) -> Any:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def _trim_key(cls, value: Any) -> Any:
        """A key pasted into a dashboard often brings a space or a line break with it."""
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _platform_origin(self) -> Settings:
        url = self.render_external_url.strip().rstrip("/")
        if url.startswith("https://") and url not in self.cors_origins:
            self.cors_origins = [*self.cors_origins, url]
        return self

    @property
    def llm_enabled(self) -> bool:
        return bool(self.gemini_api_key.get_secret_value())


@lru_cache
def get_settings() -> Settings:
    return Settings()
