from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.database import get_db
from app.deps import get_current_user
from app.models import User
from app.routers.search import retrieve_project_results
from app.schemas.chat import ChatRequest, ChatResponse, SavedChatResponse
from app.schemas.search import SearchRequest
from app.services.chat_context import CLARIFICATION_ANSWER, may_need_context, resolve_question
from app.services.chat_history import prepare_chat, save_chat
from app.services.llm_provider import GroqProvider, LLMProviderError
from app.services.rag import answer_question

router = APIRouter(tags=["chat"])


@router.post("/api/projects/{project_id}/chat", response_model=SavedChatResponse)
async def chat_with_project(
    project_id: UUID, payload: ChatRequest, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SavedChatResponse:
    user_id = current_user.id
    needs_context = may_need_context(payload.question)
    saved, history = await run_in_threadpool(prepare_chat, db, project_id, user_id, payload, needs_context)
    if saved is not None:
        return saved

    settings = get_settings()
    provider = GroqProvider(settings.groq_api_key.get_secret_value(), settings.groq_model)
    try:
        query = await resolve_question(payload.question, history, provider) if needs_context else payload.question
        if query is None:
            answer = ChatResponse(
                answer=CLARIFICATION_ANSWER, sources=[], cited_source_ids=[], provider=provider.name, model=provider.model,
            )
        else:
            search = SearchRequest(query=query)
            results = await run_in_threadpool(retrieve_project_results, project_id, search, db, user_id)
            answer = await answer_question(
                payload.question, results, provider, resolved_question=query if query != payload.question else None,
            )
    except LLMProviderError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from None
    return await run_in_threadpool(save_chat, db, project_id, user_id, payload, answer)
