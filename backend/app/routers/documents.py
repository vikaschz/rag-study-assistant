import asyncio
import logging
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from filelock import Timeout
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.database import get_db
from app.services.progress import track_generation
from app.deps import get_current_user, select_provider
from app.models import Document, DocumentChunk, DocumentPage, Project, User
from app.routers.projects import get_owned_project
from app.schemas.document import DocumentPageRead, DocumentPagesRead, DocumentRead
from app.schemas.summary import SummaryRequest, SummaryResponse
from app.services import document_storage
from app.services.document_index import IndexingError, commit_index, index_document
from app.services.document_extractor import ExtractionError, extract_document
from app.services.document_storage import DocumentFileError
from app.services.document_summary import MAX_DOCUMENT_CHARS, SUMMARY_TIMEOUT, detailed_step, summarize_document, summary_too_large
from app.services.llm_provider import LLMProviderError
from app.services.vector_store import VectorStore, get_vector_store

router = APIRouter(tags=["documents"])
logger = logging.getLogger(__name__)
summary_slot = asyncio.Lock()
SUMMARY_TASKS = {"short": "short_summary", "key_points": "key_points_summary", "detailed": "detailed_summary"}


@router.post(
    "/api/projects/{project_id}/documents/", response_model=DocumentRead, status_code=status.HTTP_201_CREATED
)
async def upload_document(
    project_id: uuid.UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Document:
    user_id = current_user.id
    get_owned_project(project_id, db, user_id)
    db.rollback()
    max_size_bytes = get_settings().max_upload_size_mb * 1024 * 1024
    try:
        original, stored, relative_path, file_size = await document_storage.save_upload(
            file, user_id, project_id, max_size_bytes
        )
    except DocumentFileError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from None
    except OSError:
        logger.exception("Failed to store uploaded document")
        raise HTTPException(status_code=500, detail="Could not store the uploaded document") from None
    finally:
        await file.close()

    return await run_in_threadpool(
        _process_upload, db, project_id, user_id, original, stored, relative_path, file_size
    )


def _process_upload(
    db: Session, project_id: uuid.UUID, user_id: uuid.UUID, original: str, stored: str,
    relative_path: str, file_size: int,
) -> Document:
    started = False
    try:
        store = get_vector_store()
        with store.lock(project_id):
            project = get_owned_project(project_id, db, user_id)
            started = True
            return _process_locked_upload(db, project, user_id, original, stored, relative_path, file_size, store)
    except Exception as error:
        if started:
            raise
        try:
            document_storage.remove_file(relative_path)
        except OSError:
            logger.exception("Failed to discard an upload before processing")
        if isinstance(error, (OSError, Timeout)):
            raise HTTPException(status_code=503, detail="Document processing storage is unavailable") from error
        raise


def _process_locked_upload(
    db: Session, project: Project, user_id: uuid.UUID, original: str, stored: str,
    relative_path: str, file_size: int, store: VectorStore,
) -> Document:
    document = Document(
        project_id=project.id,
        user_id=user_id,
        original_filename=original,
        stored_filename=stored,
        file_path=relative_path,
        file_type=stored.rsplit(".", 1)[-1],
        file_size=file_size,
        processing_status="processing",
    )
    db.add(document)
    try:
        db.commit()
    except Exception:
        db.rollback()
        try:
            document_storage.remove_file(relative_path)
        except OSError:
            logger.exception("Failed to clean up document after database insertion failure")
        raise HTTPException(status_code=500, detail="Could not save document metadata") from None
    db.refresh(document)
    document_id = document.id
    db.commit()

    try:
        extracted_pages = extract_document(document_storage.resolve_stored_path(relative_path), document.file_type)
    except ExtractionError as error:
        return _mark_document_failed(db, document_id, str(error))
    except Exception:
        logger.exception("Unexpected error during document text extraction")
        return _mark_document_failed(db, document_id, "An unexpected error occurred during text extraction.")

    try:
        db.add_all(
            DocumentPage(document_id=document_id, page_number=page.page_number, content=page.content)
            for page in extracted_pages
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Failed to persist extracted document pages")
        return _mark_document_failed(db, document_id, "Extracted text could not be saved to the database.")
    try:
        index_document(db, project, document, store)
    except IndexingError as error:
        logger.exception("Failed to index uploaded document %s", document_id)
        return _mark_document_failed(db, document_id, str(error))
    return document


def _mark_document_failed(db: Session, document_id: uuid.UUID, message: str) -> Document:
    db.rollback()
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=500, detail="Could not update document processing status")
    document.processing_status = "failed"
    document.processing_error = message[:2000]
    try:
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Failed to record document processing error")
        raise HTTPException(status_code=500, detail="Could not record document processing status") from None
    return document


@router.get("/api/projects/{project_id}/documents/", response_model=list[DocumentRead])
def list_documents(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Document]:
    project = get_owned_project(project_id, db, current_user.id)
    return list(
        db.scalars(
            select(Document)
            .where(Document.project_id == project.id, Document.user_id == current_user.id)
            .order_by(Document.created_at.desc())
        )
    )


@router.get("/api/documents/{document_id}", response_model=DocumentRead)
def read_document(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Document:
    return _require_owned_document(db, document_id, current_user.id)


@router.get("/api/documents/{document_id}/pages/", response_model=DocumentPagesRead)
def list_document_pages(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DocumentPagesRead:
    document = _require_owned_document(db, document_id, current_user.id)
    pages = list(
        db.scalars(
            select(DocumentPage)
            .where(DocumentPage.document_id == document.id)
            .order_by(DocumentPage.page_number)
        )
    )
    return DocumentPagesRead(
        document_id=document.id,
        processing_status=document.processing_status,
        processing_error=document.processing_error,
        total_pages=len(pages),
        pages=[DocumentPageRead(page_number=page.page_number, content=page.content) for page in pages],
    )


def _require_owned_document(db: Session, document_id: uuid.UUID, user_id: uuid.UUID) -> Document:
    document = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user_id))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


def _require_study_document(db: Session, document_id: uuid.UUID, user_id: uuid.UUID, purpose: str) -> Document:
    if db.get_bind().dialect.name == "postgresql":
        db.execute(select(func.set_config("statement_timeout", "3000", True)))
    document = _require_owned_document(db, document_id, user_id)
    get_owned_project(document.project_id, db, user_id)
    if document.processing_status in {"uploaded", "processing"}:
        raise LLMProviderError(409, f"Wait for document processing to finish before generating a {purpose}.")
    if document.file_type not in document_storage.ALLOWED_TYPES.values():
        detail = ("This document format is not supported for summarization." if purpose == "summary"
                  else f"This document format cannot be used to generate a {purpose}.")
        raise LLMProviderError(422, detail)
    return document


def _load_summary_source(
    db: Session, document_id: uuid.UUID, user_id: uuid.UUID,
) -> tuple[str, list[tuple[int, str]]]:
    try:
        document = _require_study_document(db, document_id, user_id, "summary")
        total_chars = db.scalar(
            select(func.sum(func.length(DocumentPage.content))).where(DocumentPage.document_id == document_id)
        )
        if total_chars and total_chars > MAX_DOCUMENT_CHARS:
            raise summary_too_large()
        rows = db.execute(
            select(DocumentPage.page_number, DocumentPage.content)
            .where(DocumentPage.document_id == document_id)
            .order_by(DocumentPage.page_number)
        )
        pages = [(page, content) for page, content in rows if content.strip()]
        if not pages:
            raise LLMProviderError(422, "This document has no extracted text to summarize. Use a file with selectable text.")
        return document.original_filename, pages
    except OperationalError:
        raise LLMProviderError(503, "Could not load the document for summarization. Try again.") from None
    finally:
        db.rollback()


async def _wait_for_disconnect(request: Request) -> None:
    while not await request.is_disconnected():
        await asyncio.sleep(0.1)


@router.post("/api/documents/{document_id}/summary", dependencies=[Depends(track_generation)], response_model=SummaryResponse)
async def create_document_summary(
    document_id: uuid.UUID, payload: SummaryRequest, request: Request,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
) -> SummaryResponse:
    deadline = asyncio.get_running_loop().time() + SUMMARY_TIMEOUT
    user_id = current_user.id

    async def generate() -> SummaryResponse:
        filename, pages = await run_in_threadpool(_load_summary_source, db, document_id, user_id)
        summary_provider = select_provider(request, SUMMARY_TASKS[payload.format])
        if summary_slot.locked():
            raise LLMProviderError(429, "A document summary is already running. Try again when it finishes.")
        next_segment = total = None
        async with summary_slot:
            if payload.start_segment is not None:
                if payload.format != "detailed":
                    raise LLMProviderError(422, "Only detailed notes support continuation.")
                sections, next_segment, total = await detailed_step(
                    pages, payload.start_segment, summary_provider, deadline,
                )
            else:
                sections = await summarize_document(pages, payload.format, summary_provider, deadline)
        return SummaryResponse(
            document_id=document_id, filename=filename, format=payload.format, sections=sections,
            status="partial" if next_segment is not None else "completed" if sections else "insufficient_content",
            next_segment=next_segment, total_segments=total,
            provider=summary_provider.name, model=summary_provider.model,
        )

    work = asyncio.create_task(generate())
    disconnect = asyncio.create_task(_wait_for_disconnect(request))
    try:
        async with asyncio.timeout_at(deadline):
            done, _ = await asyncio.wait((work, disconnect), return_when=asyncio.FIRST_COMPLETED)
            if disconnect in done:
                raise HTTPException(status_code=499, detail="The summary request was canceled.")
            return await work
    except LLMProviderError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error), headers=error.headers) from None
    except TimeoutError:
        raise HTTPException(status_code=504, detail="The summary deadline expired. Try a smaller document.") from None
    finally:
        for task in (work, disconnect):
            if not task.done():
                task.cancel()
        await asyncio.gather(work, disconnect, return_exceptions=True)


@router.delete("/api/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    user_id = current_user.id
    project_id = db.scalar(select(Document.project_id).where(Document.id == document_id, Document.user_id == user_id))
    if project_id is None:
        raise HTTPException(status_code=404, detail="Document not found")
    db.rollback()

    store = get_vector_store()
    try:
        with store.lock(project_id):
            return _delete_locked_document(db, document_id, project_id, user_id, store)
    except (OSError, Timeout):
        raise HTTPException(status_code=503, detail="Document processing storage is unavailable") from None


def _delete_locked_document(db: Session, document_id: uuid.UUID, project_id: uuid.UUID,
                            user_id: uuid.UUID, store: VectorStore) -> Response:
    project = get_owned_project(project_id, db, user_id)
    document = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user_id))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    relative_path = document.file_path
    try:
        staged_path = document_storage.stage_file_removal(relative_path)
    except (OSError, ValueError):
        logger.exception("Failed to stage document file for deletion")
        raise HTTPException(status_code=500, detail="Could not delete document file") from None

    try:
        ids = list(db.scalars(select(DocumentChunk.faiss_id).where(DocumentChunk.document_id == document.id)))
        db.delete(document)
        if ids:
            index = store.load(project.id, project.vector_revision)
            if index is not None:
                store.remove(index, ids)
            commit_index(db, project, store, index)
        else:
            db.commit()
    except Exception:
        db.rollback()
        store.evict(project_id)
        if staged_path:
            try:
                document_storage.restore_staged_file(staged_path, relative_path)
            except OSError:
                logger.exception("Failed to restore document file after database deletion failure")
        raise HTTPException(status_code=500, detail="Could not delete document") from None

    try:
        document_storage.discard_staged_file(staged_path)
    except OSError:
        logger.exception("Failed to remove staged document file after database deletion")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
