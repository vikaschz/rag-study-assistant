from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

SummaryFormat = Literal["short", "detailed", "key_points"]


class SummaryRequest(BaseModel):
    format: SummaryFormat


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
    status: Literal["completed", "insufficient_content"]
    sections: list[SummarySection]
    provider: Literal["groq"] = "groq"
    model: str


class StrictOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class BatchEntry(StrictOutput):
    heading: str | None
    text: str
    segment_id: str
    excerpt: str


class BatchOutput(StrictOutput):
    entries: list[BatchEntry]


class MergeEntry(StrictOutput):
    heading: str | None
    text: str
    entry_ids: list[str]


class MergeOutput(StrictOutput):
    entries: list[MergeEntry]


class ReviewVerdict(StrictOutput):
    entry_id: str
    verdict: Literal["supported", "unsupported", "redundant"]
    duplicate_of: str | None


class ReviewOutput(StrictOutput):
    verdicts: list[ReviewVerdict]
