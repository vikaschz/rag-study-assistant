from uuid import UUID
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class SearchRequest(BaseModel):
    document_ids: list[UUID] | None = Field(default=None, min_length=1)
    query: str = Field(min_length=1, max_length=512)
    top_k: int = Field(default=5, ge=1, le=25, strict=True)

    @field_validator("query", mode="before")
    @classmethod
    def trim_query(cls, value):
        return value.strip() if isinstance(value, str) else value


class SearchResult(BaseModel):
    chunk_id: UUID
    document_id: UUID
    document_name: str
    page_number: int
    label_kind: Literal["page", "slide", "section"] = "page"
    start_char: int | None = None
    end_char: int | None = None
    chunk_text: str
    similarity_score: float


class SearchResponse(BaseModel):
    query: str
    results: list[SearchResult]
