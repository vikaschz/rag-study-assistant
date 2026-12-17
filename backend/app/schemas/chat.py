from typing import Annotated, TypedDict
from uuid import UUID
from typing import Literal

from pydantic import BaseModel, Field, StringConstraints


class ChatRequest(BaseModel):
    document_ids: list[UUID] | None = Field(default=None, min_length=1)
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]
    conversation_id: UUID | None = None
    request_id: UUID | None = None


class ChatHistoryMessage(TypedDict):
    role: str
    content: str


class ChatSource(BaseModel):
    source_id: str
    document_id: UUID
    filename: str
    page_number: int
    label_kind: Literal["page", "slide", "section"] = "page"
    start_char: int | None = None
    end_char: int | None = None
    chunk_id: UUID | None = None
    similarity: float | None
    excerpt: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[ChatSource]
    cited_source_ids: list[str]
    provider: str
    model: str


class SavedChatResponse(ChatResponse):
    conversation_id: UUID
