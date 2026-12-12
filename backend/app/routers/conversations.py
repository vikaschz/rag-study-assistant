from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import Conversation, ConversationMessage, User
from app.routers.projects import get_owned_project
from app.schemas.conversation import ConversationRead, MessageRead
from app.services.chat_history import require_conversation

router = APIRouter(prefix="/api", tags=["conversations"])


@router.post("/projects/{project_id}/conversations", response_model=ConversationRead, status_code=status.HTTP_201_CREATED)
def create_conversation(
    project_id: UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
) -> Conversation:
    get_owned_project(project_id, db, current_user.id, for_update=True)
    conversation = Conversation(project_id=project_id, user_id=current_user.id, title="New conversation")
    db.add(conversation)
    db.commit()
    return conversation


@router.get("/projects/{project_id}/conversations", response_model=list[ConversationRead])
def list_conversations(
    project_id: UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
) -> list[Conversation]:
    get_owned_project(project_id, db, current_user.id)
    return list(db.scalars(
        select(Conversation)
        .where(Conversation.project_id == project_id, Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc(), Conversation.id)
    ))


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageRead])
def list_messages(
    conversation_id: UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
) -> list[ConversationMessage]:
    require_conversation(db, conversation_id, current_user.id)
    return list(db.scalars(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation_id)
        .order_by(ConversationMessage.position)
    ))


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
) -> Response:
    db.delete(require_conversation(db, conversation_id, current_user.id, for_update=True))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
