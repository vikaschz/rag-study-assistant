from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Conversation, ConversationMessage, Document
from app.routers.projects import get_owned_project
from app.schemas.chat import ChatHistoryMessage, ChatRequest, ChatResponse, SavedChatResponse

HISTORY_MAX_MESSAGES = 8
HISTORY_MESSAGE_CHARS = 400


def require_conversation(
    db: Session, conversation_id: UUID, user_id: UUID, *, project_id: UUID | None = None, for_update: bool = False,
) -> Conversation:
    statement = select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id)
    if project_id is not None:
        statement = statement.where(Conversation.project_id == project_id)
    conversation = db.scalar(statement.with_for_update() if for_update else statement)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


def validate_selection(db, project_id, user_id, ids):
    if ids is None:
        return
    found = set(db.scalars(select(Document.id).where(
        Document.project_id == project_id, Document.user_id == user_id, Document.id.in_(ids))))
    if not found or found != set(ids):
        raise HTTPException(404, "Document not found")


def prior_answer(db: Session, project_id: UUID, user_id: UUID, payload: ChatRequest) -> SavedChatResponse | None:
    if payload.request_id is None:
        return None

    messages = db.scalars(
        select(ConversationMessage)
        .join(ConversationMessage.conversation)
        .where(
            Conversation.project_id == project_id,
            Conversation.user_id == user_id,
            ConversationMessage.request_id == payload.request_id,
        )
    ).all()
    if not messages:
        return None

    by_role = {message.role: message for message in messages}
    user, assistant = by_role["user"], by_role["assistant"]
    if user.content != payload.question or (
        payload.conversation_id is not None and user.conversation_id != payload.conversation_id
    ):
        raise HTTPException(status_code=409, detail="This request ID was already used for a different message.")

    if payload.document_ids is not None and any(
        UUID(source["document_id"]) not in payload.document_ids for source in assistant.sources
    ):
        raise HTTPException(409, "Request ID belongs to another selection.")
    return SavedChatResponse(
        conversation_id=assistant.conversation_id, answer=assistant.content, sources=assistant.sources,
        cited_source_ids=assistant.cited_source_ids, provider=assistant.provider, model=assistant.model,
    )


def prepare_chat(
    db: Session, project_id: UUID, user_id: UUID, payload: ChatRequest, include_history: bool,
) -> tuple[SavedChatResponse | None, list[ChatHistoryMessage]]:
    try:
        get_owned_project(project_id, db, user_id)
        validate_selection(db, project_id, user_id, payload.document_ids)
        if payload.conversation_id is not None:
            require_conversation(db, payload.conversation_id, user_id, project_id=project_id)
        saved = prior_answer(db, project_id, user_id, payload)
        if saved is not None or payload.conversation_id is None or not include_history:
            return saved, []

        newest_first = db.execute(
            select(ConversationMessage.role, func.substr(ConversationMessage.content, 1, HISTORY_MESSAGE_CHARS))
            .where(ConversationMessage.conversation_id == payload.conversation_id)
            .order_by(ConversationMessage.position.desc())
            .limit(HISTORY_MAX_MESSAGES)
        ).all()
        return None, [ChatHistoryMessage(role=role, content=content) for role, content in reversed(newest_first)]
    finally:
        db.rollback()


def save_chat(
    db: Session, project_id: UUID, user_id: UUID, payload: ChatRequest, answer: ChatResponse,
) -> SavedChatResponse:
    # Serialize writes for this project so concurrent retries also deduplicate
    # when neither request knows the conversation ID yet.
    get_owned_project(project_id, db, user_id, for_update=True)
    conversation = None
    if payload.conversation_id is not None:
        conversation = require_conversation(db, payload.conversation_id, user_id, project_id=project_id, for_update=True)
    saved = prior_answer(db, project_id, user_id, payload)
    if saved is not None:
        db.rollback()
        return saved

    now = datetime.now(UTC)
    position = 0
    if conversation is None:
        conversation = Conversation(
            project_id=project_id, user_id=user_id, title="New conversation", created_at=now, updated_at=now,
        )
        db.add(conversation)
        db.flush()
    else:
        position = db.scalar(
            select(func.max(ConversationMessage.position)).where(ConversationMessage.conversation_id == conversation.id)
        ) or 0

    if position == 0:
        conversation.title = " ".join(payload.question.split())[:80].rstrip()
    conversation.updated_at = now
    request_id = payload.request_id or uuid4()
    db.add_all([
        ConversationMessage(
            conversation_id=conversation.id, request_id=request_id, position=position + 1,
            role="user", content=payload.question, created_at=now,
        ),
        ConversationMessage(
            conversation_id=conversation.id, request_id=request_id, position=position + 2,
            role="assistant", content=answer.answer, sources=[source.model_dump(mode="json") for source in answer.sources],
            cited_source_ids=answer.cited_source_ids, provider=answer.provider, model=answer.model, created_at=now,
        ),
    ])
    db.commit()
    return SavedChatResponse(conversation_id=conversation.id, **answer.model_dump())
