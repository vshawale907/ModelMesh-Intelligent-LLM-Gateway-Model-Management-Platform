"""Typed, validated application settings loaded from environment variables."""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_WEAK_SECRET_MARKERS = (
    "replace-with",
    "change-me",
    "changeme",
    "secret",
    "example",
    "default",
    "password",
)


class Environment(StrEnum):
    """Supported runtime deployment environments."""

    DEVELOPMENT = "development"
    TESTING = "testing"
    STAGING = "staging"
    PRODUCTION = "production"


class LogFormat(StrEnum):
    """Structured log output formats."""

    JSON = "json"
    CONSOLE = "console"


class Settings(BaseSettings):
    """Centralized, validated runtime configuration for ModelMesh."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # --- Application ---
    app_name: str = Field(default="ModelMesh", alias="APP_NAME")
    app_env: Environment = Field(default=Environment.DEVELOPMENT, alias="APP_ENV")
    app_debug: bool = Field(default=False, alias="APP_DEBUG")
    app_host: str = Field(default="0.0.0.0", alias="APP_HOST")  # noqa: S104
    app_port: int = Field(default=8000, ge=1, le=65535, alias="APP_PORT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    log_format: LogFormat = Field(default=LogFormat.JSON, alias="LOG_FORMAT")
    api_v1_prefix: str = Field(default="/api/v1", alias="API_V1_PREFIX")
    cors_allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"],
        alias="CORS_ALLOWED_ORIGINS",
    )
    cors_allow_credentials: bool = Field(default=True, alias="CORS_ALLOW_CREDENTIALS")

    # --- Database (PostgreSQL) ---
    database_url: SecretStr = Field(
        default=SecretStr(
            "postgresql+asyncpg://modelmesh:change-me-local-only@localhost:5432/modelmesh"
        ),
        alias="DATABASE_URL",
    )
    database_pool_size: int = Field(default=10, ge=1, le=100, alias="DATABASE_POOL_SIZE")
    database_max_overflow: int = Field(default=20, ge=0, le=200, alias="DATABASE_MAX_OVERFLOW")
    database_pool_timeout_seconds: int = Field(
        default=30,
        ge=1,
        le=120,
        alias="DATABASE_POOL_TIMEOUT_SECONDS",
    )
    database_pool_recycle_seconds: int = Field(
        default=1800,
        ge=60,
        le=86400,
        alias="DATABASE_POOL_RECYCLE_SECONDS",
    )
    database_echo: bool = Field(default=False, alias="DATABASE_ECHO")

    # --- Redis ---
    redis_url: SecretStr = Field(
        default=SecretStr("redis://localhost:6379/0"),
        alias="REDIS_URL",
    )
    redis_key_prefix: str = Field(default="modelmesh", alias="REDIS_KEY_PREFIX")
    redis_connect_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        le=60.0,
        alias="REDIS_CONNECT_TIMEOUT_SECONDS",
    )
    redis_socket_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        le=60.0,
        alias="REDIS_SOCKET_TIMEOUT_SECONDS",
    )

    # --- Security Secrets ---
    jwt_secret_key: SecretStr = Field(
        default=SecretStr("replace-with-at-least-32-byte-random-secret"),
        alias="JWT_SECRET_KEY",
    )
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_access_token_expire_minutes: int = Field(
        default=30,
        ge=1,
        le=1440,
        alias="JWT_ACCESS_TOKEN_EXPIRE_MINUTES",
    )
    jwt_refresh_token_expire_days: int = Field(
        default=7,
        ge=1,
        le=90,
        alias="JWT_REFRESH_TOKEN_EXPIRE_DAYS",
    )
    api_key_hmac_secret: SecretStr = Field(
        default=SecretStr("replace-with-separate-32-byte-random-secret"),
        alias="API_KEY_HMAC_SECRET",
    )
    api_key_prefix: str = Field(default="mm_live", alias="API_KEY_PREFIX")

    # --- Privacy & Request Guards ---
    log_prompt_content: bool = Field(default=False, alias="LOG_PROMPT_CONTENT")
    log_response_content: bool = Field(default=False, alias="LOG_RESPONSE_CONTENT")
    max_request_body_bytes: int = Field(
        default=2_097_152,
        ge=1024,
        le=52_428_800,
        alias="MAX_REQUEST_BODY_BYTES",
    )

    # --- Health Check Timeouts ---
    health_check_timeout_seconds: float = Field(
        default=3.0,
        gt=0,
        le=30.0,
        alias="HEALTH_CHECK_TIMEOUT_SECONDS",
    )

    # --- LLM Providers (Server-side only; NEVER expose to frontend) ---
    openai_api_key: SecretStr | None = Field(default=None, alias="OPENAI_API_KEY")
    openai_base_url: str = Field(
        default="https://api.openai.com/v1",
        alias="OPENAI_BASE_URL",
    )
    gemini_api_key: SecretStr | None = Field(default=None, alias="GEMINI_API_KEY")
    gemini_base_url: str = Field(
        default="https://generativelanguage.googleapis.com/v1beta",
        alias="GEMINI_BASE_URL",
    )
    anthropic_api_key: SecretStr | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    anthropic_base_url: str = Field(
        default="https://api.anthropic.com/v1",
        alias="ANTHROPIC_BASE_URL",
    )
    ollama_base_url: str = Field(
        default="http://localhost:11434",
        alias="OLLAMA_BASE_URL",
    )
    enable_mock_provider: bool = Field(default=True, alias="ENABLE_MOCK_PROVIDER")
    default_provider_timeout_seconds: float = Field(
        default=30.0,
        gt=0,
        le=300.0,
        alias="DEFAULT_PROVIDER_TIMEOUT_SECONDS",
    )
    provider_allowed_hosts: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["localhost", "127.0.0.1", "ollama"],
        alias="PROVIDER_ALLOWED_HOSTS",
    )
    allow_private_provider_hosts: bool = Field(
        default=False,
        alias="ALLOW_PRIVATE_PROVIDER_HOSTS",
    )
    distributed_resilience_backend: Literal["memory", "redis"] = Field(
        default="memory",
        alias="DISTRIBUTED_RESILIENCE_BACKEND",
    )

    @field_validator("cors_allowed_origins", "provider_allowed_hosts", mode="before")
    @classmethod
    def _parse_csv_list(cls, value: object) -> list[str]:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("Value must be a comma-separated string or list.")

    @field_validator("openai_api_key", "gemini_api_key", "anthropic_api_key", mode="before")
    @classmethod
    def _empty_secret_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        normalized = value.upper().strip()
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if normalized not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of {sorted(allowed)}.")
        return normalized

    @field_validator("api_v1_prefix")
    @classmethod
    def _validate_api_prefix(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        if not cleaned.startswith("/"):
            raise ValueError("API_V1_PREFIX must start with '/'.")
        return cleaned

    @field_validator("redis_key_prefix")
    @classmethod
    def _validate_redis_key_prefix(cls, value: str) -> str:
        cleaned = value.strip().strip(":")
        if not cleaned:
            raise ValueError("REDIS_KEY_PREFIX must not be empty.")
        return cleaned

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if not raw.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use the 'postgresql+asyncpg://' async driver.")
        return SecretStr(raw)

    @field_validator("redis_url")
    @classmethod
    def _validate_redis_url(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if not raw.startswith(("redis://", "rediss://")):
            raise ValueError("REDIS_URL must start with 'redis://' or 'rediss://'.")
        return SecretStr(raw)

    @model_validator(mode="after")
    def _validate_security_invariants(self) -> Settings:
        if self.cors_allow_credentials and "*" in self.cors_allowed_origins:
            raise ValueError(
                "CORS_ALLOWED_ORIGINS cannot include '*' when credentials are allowed."
            )

        for origin in self.cors_allowed_origins:
            if origin != "*" and not origin.startswith(("http://", "https://")):
                raise ValueError(f"Invalid CORS origin '{origin}': must use http:// or https://.")

        if self.app_env in {Environment.STAGING, Environment.PRODUCTION}:
            if self.app_debug:
                raise ValueError("APP_DEBUG must be false in staging and production environments.")

            jwt_secret = self.jwt_secret_key.get_secret_value()
            hmac_secret = self.api_key_hmac_secret.get_secret_value()
            self._assert_strong_secret("JWT_SECRET_KEY", jwt_secret)
            self._assert_strong_secret("API_KEY_HMAC_SECRET", hmac_secret)
            if jwt_secret == hmac_secret:
                raise ValueError("JWT_SECRET_KEY and API_KEY_HMAC_SECRET must be distinct values.")

            db_url = self.database_url.get_secret_value().lower()
            if "change-me" in db_url:
                raise ValueError("DATABASE_URL contains a placeholder password.")

            if self.log_prompt_content or self.log_response_content:
                raise ValueError(
                    "LOG_PROMPT_CONTENT and LOG_RESPONSE_CONTENT must be false in production."
                )

        return self

    @staticmethod
    def _assert_strong_secret(name: str, value: str) -> None:
        if len(value) < 32:
            raise ValueError(f"{name} must be at least 32 characters long.")
        lowered = value.lower()
        if any(marker in lowered for marker in _WEAK_SECRET_MARKERS):
            raise ValueError(f"{name} must not use a placeholder or weak default value.")

    @property
    def is_production_like(self) -> bool:
        """Return True for staging or production environments."""
        return self.app_env in {Environment.STAGING, Environment.PRODUCTION}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings loaded from the environment."""
    return Settings()
