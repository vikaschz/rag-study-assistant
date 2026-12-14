import asyncio
import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.database import get_db
from app.deps import get_current_user, get_groq_provider
from app.models import Document, DocumentPage, User
from app.routers.search import retrieve_project_results
from app.schemas.chat import ChatRequest, ChatResponse, SavedChatResponse
from app.schemas.search import SearchRequest, SearchResult
from app.services.chat_context import CLARIFICATION_ANSWER, may_need_context, resolve_question
from app.services.chat_history import prepare_chat, save_chat
from app.services.llm_provider import GroqProvider, LLMProviderError
from app.services.rag import STUDY_QUESTION, answer_question

router = APIRouter(tags=["chat"])
MAX_PAGE_CONTEXT_CHARS = 4_500
STUDY_SUBJECT_PREFIX = re.compile(
    r"^(?:please\s+)?(?:(?:explain|describe|compare)\s+)?(?:the\s+)?(?:(?:types|kinds|categories)\s+of\s+)?",
    re.I,
)


def _study_page_context(
    db: Session, results: list[SearchResult], project_id: UUID, user_id: UUID, question: str,
) -> tuple[list[SearchResult], dict[int, str]]:
    """Prefer the matched section heading and include the preceding page for worked examples."""
    page_keys = {(hit.document_id, page) for hit in results for page in (hit.page_number, hit.page_number - 1)}
    subject = " ".join(STUDY_SUBJECT_PREFIX.sub("", question, count=1).strip(" .?!").split())
    heading = re.compile(rf"^(?:\d+(?:\.\d+)*\.?\s+|#+\s+)?{re.escape(subject)}\s*$", re.I)
    try:
        rows = db.execute(
            select(DocumentPage.document_id, DocumentPage.page_number,
                   func.substr(DocumentPage.content, 1, MAX_PAGE_CONTEXT_CHARS))
            .join(Document, DocumentPage.document_id == Document.id)
            .where(
                Document.project_id == project_id, Document.user_id == user_id,
                tuple_(DocumentPage.document_id, DocumentPage.page_number).in_(page_keys),
            )
        )
        pages = {(document, page): text.strip() for document, page, text in rows if text.strip()}
    finally:
        db.rollback()

    anchor_index = 0
    if subject:
        for index, hit in enumerate(results):
            page_text = pages.get((hit.document_id, hit.page_number), "")
            if hit.chunk_text in page_text and any(
                heading.fullmatch(" ".join(line.split())) for line in page_text.splitlines()
            ):
                anchor_index = index
                break
    anchor = results[anchor_index]
    context = {}
    for page in (anchor.page_number, anchor.page_number - 1):
        text = pages.get((anchor.document_id, page))
        if text and (page != anchor.page_number or anchor.chunk_text in text):
            context[page] = text
    return [anchor, *results[:anchor_index], *results[anchor_index + 1:]], context


@router.post("/api/projects/{project_id}/chat", response_model=SavedChatResponse)
async def chat_with_project(
    project_id: UUID, payload: ChatRequest, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    provider: GroqProvider = Depends(get_groq_provider),
) -> SavedChatResponse:
    user_id = current_user.id
    needs_context = may_need_context(payload.question)
    saved, history = await run_in_threadpool(prepare_chat, db, project_id, user_id, payload, needs_context)
    if saved is not None:
        return saved

    try:
        async with asyncio.timeout(180):
            query = await resolve_question(payload.question, history, provider) if needs_context else payload.question
            if query is None:
                answer = ChatResponse(
                    answer=CLARIFICATION_ANSWER, sources=[], cited_source_ids=[], provider=provider.name, model=provider.model,
                )
            else:
                search = SearchRequest(query=query)
                results = await run_in_threadpool(retrieve_project_results, project_id, search, db, user_id)
                page_context = None
                if results and STUDY_QUESTION.search(payload.question):
                    results, page_context = await run_in_threadpool(
                        _study_page_context, db, results, project_id, user_id, query,
                    )
                answer = await answer_question(
                    payload.question, results, provider, resolved_question=query if query != payload.question else None,
                    page_context=page_context,
                )
    except LLMProviderError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error), headers=error.headers) from None
    except TimeoutError:
        raise HTTPException(status_code=504, detail="The chat request timed out. Try again.") from None
    return await run_in_threadpool(save_chat, db, project_id, user_id, payload, answer)
