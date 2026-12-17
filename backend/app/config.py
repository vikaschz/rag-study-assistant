from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    embedding_batch_size: int = Field(default=32, ge=1)
    chunk_size: int = Field(default=200, ge=1)
    chunk_overlap: int = Field(default=30, ge=0)
    min_chunk_size: int = Field(default=20, ge=1)
    vector_storage_path: Path = Path(__file__).resolve().parents[1] / "storage" / "vectors"
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = "openai/gpt-oss-20b"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.1-flash-lite"

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", enable_decoding=False
    )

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
