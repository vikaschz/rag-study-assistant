from functools import lru_cache
from pathlib import Path
from typing import Literal, NamedTuple

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


ProviderName = Literal["groq", "gemini", "ollama"]
GenerationTask = Literal["chat", "quiz", "short_summary", "key_points_summary", "detailed_summary", "exam"]


class GenerationConfig(NamedTuple):
    provider: ProviderName
    model: str
    api_key: SecretStr


class Settings(BaseSettings):
    database_url: str
    jwt_secret_key: str
    google_client_id: str = ""
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_from_email: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    max_upload_size_mb: int = 20
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    chat_top_k: int = Field(default=8, ge=1, le=25)
    min_similarity: float = Field(default=0.25, ge=-1, le=1)
    rerank_enabled: bool = False
    rerank_model: str = Field(default="cross-encoder/ms-marco-MiniLM-L-6-v2", min_length=1)
    rrf_k: int = Field(default=60, ge=1)
    duplicate_ratio: float = Field(default=0.85, gt=0, le=1)

    @field_validator("embedding_model", "rerank_model")
    @classmethod
    def nonempty_model(cls, value):
        if not value.strip():
            raise ValueError("Model name cannot be empty")
        return value.strip()

    embedding_batch_size: int = Field(default=32, ge=1)
    chunk_size: int = Field(default=200, ge=1)
    chunk_overlap: int = Field(default=30, ge=0)
    min_chunk_size: int = Field(default=20, ge=1)
    vector_storage_path: Path = Path(__file__).resolve().parents[1] / "storage" / "vectors"
    llm_provider: ProviderName = "groq"
    ollama_model: str = ""
    groq_max_concurrency: int = Field(default=1, ge=1, le=10)
    groq_rpm: int = Field(default=10, ge=1)
    groq_tpm: int = Field(default=8000, ge=1)
    groq_api_key: SecretStr = SecretStr("")
    groq_reasoning_effort: Literal["low", "medium", "high"] = "medium"
    groq_model: str = "openai/gpt-oss-120b"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.1-flash-lite"

    chat_provider: ProviderName | None = None
    chat_model: str = ""
    chat_api_key: SecretStr = SecretStr("")
    quiz_provider: ProviderName | None = None
    quiz_model: str = ""
    quiz_api_key: SecretStr = SecretStr("")
    summary_provider: ProviderName | None = None
    summary_model: str = ""
    summary_api_key: SecretStr = SecretStr("")
    short_summary_provider: ProviderName | None = None
    short_summary_model: str = ""
    short_summary_api_key: SecretStr = SecretStr("")
    key_points_summary_provider: ProviderName | None = None
    key_points_summary_model: str = ""
    key_points_summary_api_key: SecretStr = SecretStr("")
    detailed_summary_provider: ProviderName | None = None
    detailed_summary_model: str = ""
    detailed_summary_api_key: SecretStr = SecretStr("")
    exam_provider: ProviderName | None = None
    exam_model: str = ""
    exam_api_key: SecretStr = SecretStr("")

    model_config = SettingsConfigDict(
        hide_input_in_errors=True,
        env_file=".env", env_file_encoding="utf-8", extra="ignore", enable_decoding=False
    )

    @field_validator(
        "chat_provider", "quiz_provider", "summary_provider", "short_summary_provider",
        "key_points_summary_provider", "detailed_summary_provider", "exam_provider", mode="before",
    )
    @classmethod
    def optional_provider(cls, value):
        if isinstance(value, str):
            return value.strip().lower() or None
        return value

    def generation_config(self, task: GenerationTask) -> GenerationConfig:
        """Inherit individual fields only within the selected provider."""
        is_summary = task.endswith("_summary")
        parent = (self.summary_provider if is_summary else None) or self.llm_provider
        provider = getattr(self, f"{task}_provider") or parent
        model = getattr(self, f"{task}_model").strip()
        key = getattr(self, f"{task}_api_key")
        if is_summary and provider == parent:
            model = model or self.summary_model.strip()
            if not key.get_secret_value().strip():
                key = self.summary_api_key
        model = model or getattr(self, f"{provider}_model").strip()
        if provider == "ollama":
            key = SecretStr("")
        elif not key.get_secret_value().strip():
            key = getattr(self, f"{provider}_api_key")
        return GenerationConfig(provider, model, key)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            value = value.split(",")
        origins = [origin.strip() for origin in value if origin.strip()]
        if "*" in origins:
            raise ValueError("CORS_ORIGINS must list explicit origins when credentials are enabled.")
        return origins

    @field_validator("access_token_expire_minutes")
    @classmethod
    def positive_expiration(cls, value: int) -> int:
        if value < 1:
            raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES must be positive")
        return value

    @field_validator("max_upload_size_mb")
    @classmethod
    def positive_upload_limit(cls, value: int) -> int:
        if value < 1:
            raise ValueError("MAX_UPLOAD_SIZE_MB must be positive")
        return value

    @model_validator(mode="after")
    def validate_chunk_sizes(self):
        if self.chunk_overlap >= self.chunk_size or self.min_chunk_size > self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be below CHUNK_SIZE and MIN_CHUNK_SIZE must fit within it")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
