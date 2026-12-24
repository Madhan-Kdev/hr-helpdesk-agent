"""Application configuration loaded from environment variables and root .env."""

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve PROJECT-A-ANTIGRAVITY/.env regardless of the current working directory.
PROJECT_ROOT = Path(__file__).resolve().parents[3]
ROOT_ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables."""

    APP_NAME: str = "HR/IT Helpdesk Agent"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    API_VERSION: str = "1.0.0"

    DATABASE_URL: str = (
        "postgresql+psycopg://helpdesk_user:change_me_in_local_env@localhost:5432/helpdesk_db"
    )
    SEED_DEMO_DATA: bool = False

    # Placeholders for later LLM integration phases
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    GROQ_API_BASE_URL: str = "https://api.groq.com/openai/v1"
    GROQ_TIMEOUT_SECONDS: float = 30.0

    # Phase 2 RAG & Vector Database settings
    DOCUMENTS_DIR: str = str(PROJECT_ROOT / "documents")
    CHROMA_PERSIST_DIR: str = str(PROJECT_ROOT / "backend" / "data" / "chroma_db")
    CHROMA_COLLECTION_NAME: str = "hr_it_policies"
    EMBEDDING_MODEL_NAME: str = "all-MiniLM-L6-v2"
    RAG_TOP_K: int = 4
    RAG_CHUNK_SIZE: int = 600
    RAG_CHUNK_OVERLAP: int = 100
    RAG_MIN_SCORE: float = 0.25

    # Phase 4 MCP server settings (stdio transport)
    MCP_SERVER_MODULE: str = "app.mcp.server"
    MCP_REQUEST_TIMEOUT_SECONDS: float = 15.0

    # Phase 5 AI Guardrails & Security settings
    MAX_QUESTION_LENGTH: int = 1000
    PII_REDACTION_ENABLED: bool = True
    PROMPT_INJECTION_DETECTION_ENABLED: bool = True
    INJECTION_RISK_THRESHOLD: float = 0.7
    SCOPE_GUARD_ENABLED: bool = True
    OUTPUT_GUARD_ENABLED: bool = True

    # Phase 6 Voice Integration settings (Stage 6.1 foundation)
    VOICE_ENABLED: bool = False
    VOICE_STT_PROVIDER: str = "groq"
    VOICE_STT_MODEL: str = "whisper-large-v3-turbo"
    VOICE_TTS_PROVIDER: str = "groq"
    VOICE_TTS_MODEL: str = "canopylabs/orpheus-v1-english"
    VOICE_TTS_VOICE: str = "troy"
    VOICE_TTS_API_KEY: str = ""
    VOICE_AUDIO_OUTPUT_FORMAT: str = "wav"
    VOICE_MAX_AUDIO_BYTES: int = 10 * 1024 * 1024
    VOICE_MAX_AUDIO_DURATION_SECONDS: int = 60
    VOICE_PROVIDER_TIMEOUT_SECONDS: float = 30.0
    VOICE_TTS_MAX_CHUNK_CHARACTERS: int = 200
    VOICE_TTS_MAX_CHUNKS: int = 12
    VOICE_TTS_MAX_TEXT_CHARACTERS: int = 2400
    VOICE_ALLOWED_CONTENT_TYPES: list[str] | str = [
        "audio/wav",
        "audio/mpeg",
        "audio/mp3",
        "audio/webm",
        "audio/ogg",
        "audio/mp4",
        "audio/flac",
    ]

    CORS_ALLOWED_ORIGINS: list[str] | str = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    model_config = SettingsConfigDict(
        env_file=str(ROOT_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    @field_validator("CORS_ALLOWED_ORIGINS", "VOICE_ALLOWED_CONTENT_TYPES", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> list[str]:
        """Accept either a comma-separated string or a list of strings."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(origin).strip() for origin in value if str(origin).strip()]
        return ["http://localhost:5173"]

    @field_validator("VOICE_TTS_MAX_CHUNK_CHARACTERS", mode="after")
    @classmethod
    def validate_tts_chunk_limit(cls, value: int) -> int:
        """Enforce Groq Orpheus's documented 200-character per-request limit."""
        if value < 1 or value > 200:
            raise ValueError("VOICE_TTS_MAX_CHUNK_CHARACTERS must be between 1 and 200.")
        return value

    @field_validator("DOCUMENTS_DIR", "CHROMA_PERSIST_DIR", mode="after")
    @classmethod
    def resolve_project_path(cls, value: str) -> str:
        """Resolve relative storage/document paths against PROJECT_ROOT."""
        path = Path(value)
        if path.is_absolute():
            return str(path)
        return str((PROJECT_ROOT / path).resolve())

    @model_validator(mode="after")
    def validate_production_settings(self) -> "Settings":
        """Fail fast when production runs with debug enabled, wildcard CORS, or placeholder DB secrets."""
        if self.APP_ENV.strip().lower() != "production":
            return self

        if self.DEBUG:
            raise ValueError("DEBUG must be false when APP_ENV=production.")

        db_url_lower = self.DATABASE_URL.strip().lower()
        placeholders = (
            "change_me_in_local_env",
            "change_me_in_docker_env",
            "changeme",
            "your_password",
        )
        if not db_url_lower or any(token in db_url_lower for token in placeholders):
            raise ValueError(
                "DATABASE_URL must be configured with non-placeholder credentials when APP_ENV=production."
            )

        if "*" in self.CORS_ALLOWED_ORIGINS:
            raise ValueError(
                "CORS_ALLOWED_ORIGINS must not contain wildcard '*' when APP_ENV=production."
            )

        return self


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
