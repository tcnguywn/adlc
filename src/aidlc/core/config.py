"""Core platform settings loaded from environment / .env without leaking secrets."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class PlatformSettings(BaseSettings):
    """Unified settings for API, Temporal Worker, and HarnessAdapter."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    deepseek_api_key: SecretStr | None = Field(default=None, alias="DEEPSEEK_API_KEY")
    deepseek_base_url: str = Field(default="https://api.deepseek.com", alias="DEEPSEEK_BASE_URL")
    deepseek_model: str = Field(default="deepseek-flash", alias="DEEPSEEK_MODEL")

    harness_dir: Path = Field(default=Path("vendor/deepseek-harness"), alias="AIDLC_HARNESS_DIR")
    harness_node_bin: str = Field(default="node", alias="AIDLC_HARNESS_NODE_BIN")
    harness_command: str | None = Field(default=None, alias="AIDLC_HARNESS_COMMAND")
    harness_default_timeout_seconds: int = Field(default=300, alias="AIDLC_HARNESS_DEFAULT_TIMEOUT_SECONDS")

    workspaces_root: Path = Field(default=Path("./.aidlc-data/workspaces"), alias="AIDLC_WORKSPACES_ROOT")
    blobs_root: Path = Field(default=Path("./.aidlc-data/blobs"), alias="AIDLC_BLOBS_ROOT")
    storage_backend: str = Field(default="local", alias="STORAGE_BACKEND")

    database_url: str = Field(
        default="sqlite+aiosqlite:///./.aidlc-data/aidlc.db",
        alias="DATABASE_URL",
    )
    temporal_address: str = Field(default="localhost:7233", alias="TEMPORAL_ADDRESS")
    temporal_namespace: str = Field(default="default", alias="TEMPORAL_NAMESPACE")
    temporal_task_queue: str = Field(default="aidlc-main", alias="TEMPORAL_TASK_QUEUE")

    jwt_secret_key: SecretStr = Field(default=SecretStr("dev-insecure-jwt-secret-change-me"), alias="JWT_SECRET_KEY")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_expire_minutes: int = Field(default=480, alias="JWT_EXPIRE_MINUTES")

    def has_deepseek_api_key(self) -> bool:
        return self.deepseek_api_key is not None and bool(self.deepseek_api_key.get_secret_value().strip())
