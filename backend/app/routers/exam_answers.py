import asyncio
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.database import get_db
from app.deps import Provider, get_current_user, provider_for
from app.models import DocumentPage, User
from app.routers.documents import _require_owned_document, _wait_for_disconnect
from app.routers.projects import get_owned_project
from app.routers.search import retrieve_project_results
from app.schemas.exam_answer import ExamAnswerRequest, ExamAnswerResponse
from app.schemas.search import SearchRequest, SearchResult
from app.services.progress import stage, track_generation
from app.services.exam_answer import generate_exam_answer
from app.services.llm_provider import LLMProviderError

router = APIRouter(tags=["exam answers"])
PASSAGE_COUNT = {2: 4, 5: 6, 10: 8}


def _retrieve_passages(db: Session, document_id: UUID, user_id: UUID, search: SearchRequest) -> list[SearchResult]:
    try:
        document = _require_owned_document(db, document_id, user_id)
        project_id = document.project_id
        get_owned_project(project_id, db, user_id)
        if document.processing_status in {"uploaded", "processing"}:
            raise HTTPException(409, "Wait for document processing to finish before generating an exam answer.")
        has_text = db.scalar(select(DocumentPage.page_number).where(
            DocumentPage.document_id == document_id, func.length(func.trim(DocumentPage.content)) > 0,
        ).limit(1))
        if has_text is None:
            raise HTTPException(422, "This document has no extracted text. Use a file with selectable text.")
    finally:
        db.rollback()
    return retrieve_project_results(project_id, search, db, user_id, document_id=document_id)


@router.post("/api/documents/{document_id}/exam-answer", dependencies=[Depends(track_generation)], response_model=ExamAnswerResponse)
async def create_exam_answer(
    document_id: UUID, payload: ExamAnswerRequest, request: Request, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    provider: Provider = Depends(provider_for("exam")),
) -> ExamAnswerResponse:
    stage("Finding supporting passages")
    search = SearchRequest(query=payload.question, top_k=PASSAGE_COUNT[payload.marks])
    results = await run_in_threadpool(_retrieve_passages, db, document_id, current_user.id, search)
    stage(f"Writing the {payload.marks}-mark answer and checking citations")
    work = asyncio.create_task(generate_exam_answer(payload, results, provider))
    disconnect = asyncio.create_task(_wait_for_disconnect(request))
    try:
        async with asyncio.timeout(90):
            done, _ = await asyncio.wait((work, disconnect), return_when=asyncio.FIRST_COMPLETED)
            if disconnect in done:
                raise HTTPException(499, "Exam answer generation was canceled.")
            return await work
    except LLMProviderError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error), headers=error.headers) from None
    except TimeoutError:
        raise HTTPException(status_code=504, detail="The exam answer request timed out. Try again.") from None
    finally:
        work.cancel()
        disconnect.cancel()
        await asyncio.gather(work, disconnect, return_exceptions=True)
