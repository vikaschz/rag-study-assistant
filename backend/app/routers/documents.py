import logging
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from filelock import Timeout
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.database import get_db
from app.deps import get_current_user
from app.models import Document, DocumentChunk, DocumentPage, Project, User
from app.routers.projects import get_owned_project
from app.schemas.document import DocumentPageRead, DocumentPagesRead, DocumentRead
from app.services import document_storage
from app.services.document_index import IndexingError, commit_index, index_document
from app.services.document_extractor import ExtractionError, extract_document
from app.services.document_storage import DocumentFileError
from app.services.vector_store import VectorStore, get_vector_store

router = APIRouter(tags=["documents"])
logger = logging.getLogger(__name__)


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
    document = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == current_user.id))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.get("/api/documents/{document_id}/pages/", response_model=DocumentPagesRead)
def list_document_pages(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DocumentPagesRead:
    document = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == current_user.id))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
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
