"""Core platform settings loaded from a single `.env` configuration file without leaking secrets."""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from aidlc.contracts.enums import AgentId, ReasoningEffort, ThinkingType
from aidlc.contracts.execution import ExecutionBudget, LLMProfile, ThinkingConfig

DEFAULT_SKILLS_ROOT = Path(__file__).resolve().parent.parent / "definitions" / "data" / "skills"


def _split_csv_or_semicolon(raw: str) -> list[str]:
    return [part.strip() for part in re.split(r"[,;]", raw) if part.strip()]


class PlatformSettings(BaseSettings):
    """Single source of truth for API, Temporal Worker, CLI, and HarnessAdapter settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- LLM & API Key Configuration ---
    llm_provider: str = Field(default="qwen", alias="LLM_PROVIDER")
    llm_api_key: SecretStr | None = Field(default=None, alias="LLM_API_KEY")
    llm_base_url: str | None = Field(default=None, alias="LLM_BASE_URL")
    llm_model: str | None = Field(default=None, alias="LLM_MODEL")
    deepseek_api_key: SecretStr | None = Field(default=None, alias="DEEPSEEK_API_KEY")
    deepseek_api_key_env: str = Field(default="LLM_API_KEY", alias="DEEPSEEK_API_KEY_ENV")
    deepseek_base_url: str = Field(default="https://api.deepseek.com", alias="DEEPSEEK_BASE_URL")
    deepseek_model: str = Field(default="qwen4-35b", alias="DEEPSEEK_MODEL")
    llm_wire_api: str = Field(default="openai-completions", alias="LLM_WIRE_API")
    llm_thinking_format: str = Field(default="qwen", alias="LLM_THINKING_FORMAT")
    llm_context_window: int = Field(default=131072, ge=4096, alias="LLM_CONTEXT_WINDOW")
    llm_thinking_type: ThinkingType = Field(default=ThinkingType.ENABLED, alias="LLM_THINKING_TYPE")
    llm_reasoning_effort: ReasoningEffort = Field(default=ReasoningEffort.HIGH, alias="LLM_REASONING_EFFORT")
    llm_max_output_tokens: int = Field(default=16384, ge=256, le=65536, alias="LLM_MAX_OUTPUT_TOKENS")

    # --- Harness & Cordis Overlay Configuration ---
    harness_mode: str = Field(default="live", alias="AIDLC_HARNESS_MODE")
    harness_dir: Path = Field(default=Path("vendor/deepseek-harness"), alias="AIDLC_HARNESS_DIR")
    harness_node_bin: str = Field(default="node", alias="AIDLC_HARNESS_NODE_BIN")
    harness_command: str | None = Field(default=None, alias="AIDLC_HARNESS_COMMAND")
    harness_default_timeout_seconds: int = Field(default=300, alias="AIDLC_HARNESS_DEFAULT_TIMEOUT_SECONDS")
    deepseek_cordis_provider: str = Field(default="qwen-openai", alias="DEEPSEEK_CORDIS_PROVIDER")
    deepseek_cordis_llm_row_id: str = Field(default="llm-pi-ai", alias="DEEPSEEK_CORDIS_LLM_ROW_ID")

    # --- Skill Loading Configuration (Harness + Custom AI-DLC Skills) ---
    skills_enabled: bool = Field(default=True, alias="AIDLC_SKILLS_ENABLED")
    skills_include_harness_defaults: bool = Field(default=True, alias="AIDLC_SKILLS_INCLUDE_HARNESS_DEFAULTS")
    skills_root: Path | None = Field(default=None, alias="AIDLC_SKILLS_ROOT")
    skills_extra_dirs: str = Field(default="", alias="AIDLC_SKILLS_EXTRA_DIRS")
    skills_excluded: str = Field(default="", alias="AIDLC_SKILLS_EXCLUDED")

    # --- Storage & Workspaces ---
    workspaces_root: Path = Field(default=Path("./.aidlc-data/workspaces"), alias="AIDLC_WORKSPACES_ROOT")
    blobs_root: Path = Field(default=Path("./.aidlc-data/blobs"), alias="AIDLC_BLOBS_ROOT")
    storage_backend: str = Field(default="local", alias="STORAGE_BACKEND")

    # --- Domain Database & Temporal ---
    database_url: str = Field(
        default="sqlite+aiosqlite:///./.aidlc-data/aidlc.db",
        alias="DATABASE_URL",
    )
    temporal_address: str = Field(default="localhost:7233", alias="TEMPORAL_ADDRESS")
    temporal_namespace: str = Field(default="default", alias="TEMPORAL_NAMESPACE")
    temporal_task_queue: str = Field(default="aidlc-main", alias="TEMPORAL_TASK_QUEUE")

    # --- Authentication / JWT ---
    jwt_secret_key: SecretStr = Field(default=SecretStr("dev-insecure-jwt-secret-change-me"), alias="JWT_SECRET_KEY")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_expire_minutes: int = Field(default=480, alias="JWT_EXPIRE_MINUTES")

    def get_llm_api_key(self) -> str | None:
        """Return the configured LLM API key (`LLM_API_KEY` overrides `DEEPSEEK_API_KEY`)."""
        secret = self.llm_api_key or self.deepseek_api_key
        if secret is None:
            return None
        value = secret.get_secret_value().strip()
        return value or None

    def get_llm_base_url(self) -> str:
        """Return the active LLM endpoint (`LLM_BASE_URL` overrides `DEEPSEEK_BASE_URL`)."""
        if self.llm_base_url and self.llm_base_url.strip():
            return self.llm_base_url.strip()
        return self.deepseek_base_url

    def get_llm_model(self) -> str:
        """Return the active LLM model id (`LLM_MODEL` overrides `DEEPSEEK_MODEL`)."""
        if self.llm_model and self.llm_model.strip():
            return self.llm_model.strip()
        return self.deepseek_model

    def has_deepseek_api_key(self) -> bool:
        return self.get_llm_api_key() is not None

    def get_skills_root(self) -> Path:
        return (self.skills_root or DEFAULT_SKILLS_ROOT).resolve()

    def resolve_skill_dirs(self, agent_id: AgentId) -> list[Path]:
        """Return ordered custom skill directories for an agent (agent-specific -> shared -> extra)."""
        root = self.get_skills_root()
        candidates = [
            root / agent_id.value,
            root / "shared",
            *(Path(p) for p in _split_csv_or_semicolon(self.skills_extra_dirs)),
        ]
        resolved: list[Path] = []
        seen: set[Path] = set()
        for path in candidates:
            full = path.resolve()
            if full.is_dir() and full not in seen:
                seen.add(full)
                resolved.append(full)
        return resolved

    def get_excluded_skills(self) -> list[str]:
        return _split_csv_or_semicolon(self.skills_excluded)

    def build_llm_profile(self) -> LLMProfile:
        """Build an `LLMProfile` directly from the centralized `.env` settings."""
        return LLMProfile(
            provider=self.llm_provider,
            base_url=self.get_llm_base_url(),
            model=self.get_llm_model(),
            thinking=ThinkingConfig(type=self.llm_thinking_type),
            reasoning_effort=self.llm_reasoning_effort,
            max_output_tokens=self.llm_max_output_tokens,
        )

    def build_default_budget(self, *, timeout_seconds: int | None = None) -> ExecutionBudget:
        """Build an `ExecutionBudget` honoring centralized timeout & output token limits."""
        return ExecutionBudget(
            max_output_tokens=self.llm_max_output_tokens,
            timeout_seconds=timeout_seconds or self.harness_default_timeout_seconds,
        )
