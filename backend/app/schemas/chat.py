from typing import Annotated, TypedDict
from uuid import UUID

from pydantic import BaseModel, StringConstraints


class ChatRequest(BaseModel):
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
