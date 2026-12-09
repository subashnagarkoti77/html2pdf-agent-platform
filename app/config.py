from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "HTML-to-PDF Orchestration Agent"
    app_version: str = "0.1.0"
    environment: str = "development"
    log_level: str = "INFO"

    api_bearer_token: str | None = None

    # LLM Settings
    llm_provider: str = "openai_compatible"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = "sk-placeholder"
    llm_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.1
    llm_max_tokens: int = 2048
    llm_timeout_seconds: float = 45.0
    llm_max_retries: int = 3

    # Persistence
    database_url: str = "sqlite+aiosqlite:///./agent_platform.db"

    # Security & Guardrails
    workspace_dir: Path = Field(default=Path("./workspace"))
    artifacts_dir: Path = Field(default=Path("./artifacts"))
    sandbox_image: str = "html2pdf-sandbox:latest"
    sandbox_runtime: str = "runsc"
    sandbox_timeout_seconds: float = 35.0
    max_file_read_bytes: int = 262_144  # 256 KB
    max_agent_iterations: int = 10
    max_execution_seconds: float = 120.0
    max_context_messages: int = 24

    @property
    def resolved_workspace(self) -> Path:
        path = self.workspace_dir.resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def resolved_artifacts(self) -> Path:
        path = self.artifacts_dir.resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path


settings = Settings()
