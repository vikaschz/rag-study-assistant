from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

SummaryFormat = Literal["short", "detailed", "key_points"]


class SummaryRequest(BaseModel):
    format: SummaryFormat
    # Opt in to receiving one validated source group per request.
    start_segment: int | None = Field(default=None, ge=0, strict=True)


class SummaryEntry(BaseModel):
    text: str = Field(min_length=1)
    page_numbers: list[int] = Field(min_length=1)


class SummarySection(BaseModel):
    heading: str | None
    entries: list[SummaryEntry] = Field(min_length=1)


class SummaryResponse(BaseModel):
    document_id: UUID
    filename: str
    format: SummaryFormat
    status: Literal["completed", "insufficient_content", "partial"]
    next_segment: int | None = None
    total_segments: int | None = None
    sections: list[SummarySection]
    provider: Literal["groq", "gemini", "ollama"] = "groq"
    model: str


class StrictOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class BatchEvidence(StrictOutput):
    segment_id: str
    excerpt: str


class BatchEntry(StrictOutput):
    heading: str | None
    text: str
    evidence: list[BatchEvidence] = Field(min_length=1, max_length=8)


class BatchOutput(StrictOutput):
    entries: list[BatchEntry]


class MergeEntry(StrictOutput):
    heading: str | None
    text: str
    entry_ids: list[str]


class MergeOutput(StrictOutput):
    entries: list[MergeEntry]
