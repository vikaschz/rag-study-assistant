import asyncio
from bisect import bisect_right
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import accumulate
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from sqlalchemy import func, literal, select, union_all
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.database import get_db
from app.services.progress import track_generation
from app.deps import Provider, get_current_user, provider_for
from app.models import DocumentPage, User
from app.routers.documents import _require_owned_document, _require_study_document, _wait_for_disconnect
from app.routers.projects import get_owned_project
from app.schemas.quiz import (
    ActiveQuiz, Answer, Citation, InsufficientQuiz, QuestionResult, QuizRequest, QuizResult, QuizSubmission,
)
from app.services.document_summary import MAX_DOCUMENT_CHARS, SourceSegment, _document_segments
from app.services.llm_provider import LLMProviderError
from app.services.quiz import QUIZ_TIMEOUT, VerifiedQuestion, generate_quiz, sample_positions

router = APIRouter(tags=["quizzes"])
ATTEMPT_TTL = timedelta(minutes=30)
MAX_USER_ATTEMPTS = 5
MAX_ATTEMPTS = 100
SOURCE_WINDOW_CHARS = 4_200
MAX_SOURCE_WINDOWS = 24


@dataclass
class Attempt:
    owner: UUID
    view: ActiveQuiz
    questions: list[VerifiedQuestion]
    generation_id: UUID | None = None
    parameters: QuizRequest | None = None
    submission: dict[str, Answer] | None = None
    result: QuizResult | None = None


attempts: dict[UUID, Attempt] = {}
attempt_lock = asyncio.Lock()
generation_slot = asyncio.Lock()


def _now() -> datetime:
    return datetime.now(UTC)


def _prune() -> None:
    now = _now()
    for quiz_id in [quiz_id for quiz_id, attempt in attempts.items() if attempt.view.expires_at <= now]:
        del attempts[quiz_id]


def _require_attempt(quiz_id: UUID, user_id: UUID) -> Attempt:
    _prune()
    attempt = attempts.get(quiz_id)
    if attempt is None or attempt.owner != user_id:
        raise HTTPException(404, "Quiz not found or expired. Generate a new quiz to continue.")
    return attempt


def _check_document(db: Session, document_id: UUID, user_id: UUID) -> None:
    try:
        document = _require_owned_document(db, document_id, user_id)
        get_owned_project(document.project_id, db, user_id)
    finally:
        db.rollback()


def _load_quiz_source(db: Session, document_id: UUID, user_id: UUID) -> tuple[str, list[SourceSegment]]:
    try:
        document = _require_study_document(db, document_id, user_id, "quiz")
        pages = (
            select(DocumentPage.page_number, DocumentPage.content)
            .where(DocumentPage.document_id == document_id, func.length(func.trim(DocumentPage.content)) > 0)
            .order_by(DocumentPage.page_number)
        )
        page_lengths = db.execute(
            pages.with_only_columns(DocumentPage.page_number, func.length(DocumentPage.content))
        ).all()
        if sum(length for _, length in page_lengths) <= MAX_DOCUMENT_CHARS:
            segments = _document_segments(db.execute(pages).all())
        else:
            # Sample ordered windows in SQL so even a single huge page can be read in bounded slices.
            window_ends = list(accumulate((length + SOURCE_WINDOW_CHARS - 1) // SOURCE_WINDOW_CHARS
                                          for _, length in page_lengths))
            windows = []
            for position in sample_positions(window_ends[-1], MAX_SOURCE_WINDOWS):
                index = bisect_right(window_ends, position)
                page, _ = page_lengths[index]
                offset = (position - (window_ends[index - 1] if index else 0)) * SOURCE_WINDOW_CHARS
                windows.append(
                    select(DocumentPage.page_number, literal(offset),
                           func.substr(DocumentPage.content, offset + 1, SOURCE_WINDOW_CHARS))
                    .where(DocumentPage.document_id == document_id, DocumentPage.page_number == page)
                )
            rows = sorted(db.execute(union_all(*windows)).all())
            segments = [
                SourceSegment(page, offset + segment.offset, segment.text)
                for page, offset, content in rows
                for segment in _document_segments([(page, content)])
            ]
        if not segments:
            raise LLMProviderError(422, "This document has no extracted text for a quiz. Use a file with selectable text.")
        return document.original_filename, segments
    except OperationalError:
        raise LLMProviderError(503, "Could not load the document for quiz generation. Try again.") from None
    finally:
        db.rollback()


@router.post("/api/documents/{document_id}/quiz", dependencies=[Depends(track_generation)], response_model=ActiveQuiz | InsufficientQuiz)
async def create_quiz(
    document_id: UUID, payload: QuizRequest, request: Request, response: Response,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
    provider: Provider = Depends(provider_for("quiz")),
    replay_id: UUID | None = Header(None, alias="X-Generation-ID"),
) -> ActiveQuiz | InsufficientQuiz:
    user_id = current_user.id
    deadline = asyncio.get_running_loop().time() + QUIZ_TIMEOUT
    response.headers["Cache-Control"] = "no-store"

    async def generate() -> ActiveQuiz | InsufficientQuiz:
        filename, segments = await run_in_threadpool(_load_quiz_source, db, document_id, user_id)
        if replay_id is not None:
            async with attempt_lock:
                _prune()
                for attempt in attempts.values():
                    if attempt.owner != user_id or attempt.generation_id != replay_id:
                        continue
                    if (attempt.view.document_id != document_id or attempt.parameters != payload
                            or attempt.result is not None):
                        raise HTTPException(409, "This request ID was already used for a different or completed quiz.")
                    return attempt.view
        if generation_slot.locked():
            raise LLMProviderError(429, "A quiz is already generating. Try again when it finishes.")
        async with generation_slot:
            async with attempt_lock:
                _prune()
                if len(attempts) >= MAX_ATTEMPTS or sum(item.owner == user_id for item in attempts.values()) >= MAX_USER_ATTEMPTS:
                    raise LLMProviderError(429, "Too many recent quizzes. Wait for an attempt to expire.")
            questions = await generate_quiz(segments, payload, provider, deadline)
            if not questions:
                return InsufficientQuiz()
            await run_in_threadpool(_check_document, db, document_id, user_id)
            view = ActiveQuiz(
                quiz_id=uuid4(), document_id=document_id, filename=filename,
                expires_at=_now() + ATTEMPT_TTL, questions=[item.public() for item in questions],
            )
            async with attempt_lock:
                attempts[view.quiz_id] = Attempt(user_id, view, questions, replay_id, payload)
            return view

    work = asyncio.create_task(generate())
    disconnect = asyncio.create_task(_wait_for_disconnect(request))
    try:
        async with asyncio.timeout_at(deadline):
            done, _ = await asyncio.wait((work, disconnect), return_when=asyncio.FIRST_COMPLETED)
            if disconnect in done:
                raise HTTPException(499, "Quiz generation was canceled.")
            return await work
    except LLMProviderError as error:
        raise HTTPException(error.status_code, detail=str(error), headers=error.headers) from None
    except TimeoutError:
        raise HTTPException(504, "Quiz generation timed out. Try again.") from None
    finally:
        for task in (work, disconnect):
            if not task.done():
                task.cancel()
        await asyncio.gather(work, disconnect, return_exceptions=True)


async def _authorize_attempt(db: Session, quiz_id: UUID, user_id: UUID) -> None:
    async with attempt_lock:
        document_id = _require_attempt(quiz_id, user_id).view.document_id
    await run_in_threadpool(_check_document, db, document_id, user_id)


@router.get("/api/quizzes/{quiz_id}", response_model=ActiveQuiz | QuizResult)
async def get_quiz(
    quiz_id: UUID, response: Response, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ActiveQuiz | QuizResult:
    user_id = current_user.id
    await _authorize_attempt(db, quiz_id, user_id)
    response.headers["Cache-Control"] = "no-store"
    async with attempt_lock:
        attempt = _require_attempt(quiz_id, user_id)
        return attempt.result if attempt.result is not None else attempt.view


def _normalize_answers(attempt: Attempt, payload: QuizSubmission) -> dict[str, Answer]:
    questions = {question.id: question.type for question in attempt.view.questions}
    answers = {}
    for answer in payload.answers:
        kind = questions.get(answer.question_id)
        if kind is None or answer.question_id in answers:
            raise HTTPException(422, "Unknown or duplicate quiz question.")
        if (kind == "mcq" and answer.text is not None) or (kind == "short_answer" and answer.option_id is not None):
            raise HTTPException(422, "The submitted answer does not match its question type.")
        answers[answer.question_id] = answer.model_copy(update={"text": (answer.text or "").strip() or None})
    return {key: item for key, item in answers.items() if item.option_id is not None or item.text is not None}


def _score(attempt: Attempt, answers: dict[str, Answer]) -> QuizResult:
    results = []
    for item, public in zip(attempt.questions, attempt.view.questions, strict=True):
        candidate = item.candidate
        answer = answers.get(item.id)
        selected = answer.option_id if answer else None
        results.append(QuestionResult(
            question=public, selected_option_id=selected, correct_option_id=candidate.correct_option_id,
            is_correct=selected == candidate.correct_option_id if candidate.type == "mcq" else None,
            response_text=answer.text if answer else None, reference_answer=candidate.reference_answer,
            key_points=candidate.key_points, evaluation_guidance=candidate.evaluation_guidance,
            explanation=candidate.explanation, citation=Citation(
                filename=attempt.view.filename, page_number=item.segment.page, excerpt=candidate.excerpt,
            ),
        ))
    return QuizResult(
        **attempt.view.model_dump(exclude={"status", "questions"}),
        mcq_correct=sum(item.is_correct is True for item in results),
        mcq_total=sum(item.is_correct is not None for item in results), results=results,
    )


@router.post("/api/quizzes/{quiz_id}/submit", response_model=QuizResult)
async def submit_quiz(
    quiz_id: UUID, payload: QuizSubmission, response: Response,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
) -> QuizResult:
    user_id = current_user.id
    await _authorize_attempt(db, quiz_id, user_id)
    response.headers["Cache-Control"] = "no-store"
    async with attempt_lock:
        attempt = _require_attempt(quiz_id, user_id)
        answers = _normalize_answers(attempt, payload)
        if attempt.result is not None:
            if attempt.submission != answers:
                raise HTTPException(409, "This quiz has already been submitted.")
            return attempt.result
        result = _score(attempt, answers)
        attempt.submission = answers
        attempt.result = result
        return result
