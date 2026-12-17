import logging
import re
from dataclasses import asdict
from uuid import uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Document, DocumentChunk, DocumentPage, Project
from app.services.embedding_service import embedding_service
from app.services.text_chunker import chunk_page
from app.services.vector_store import VectorStore

logger = logging.getLogger(__name__)


class IndexingError(Exception):
    pass


def embedding_text(chunk, content):
    """Only prepend a recognizable heading preceding this page-local slice."""
    prefix = content[:chunk.start_char].rpartition("\n")[0]
    for line in reversed(prefix.splitlines()):
        title = line.strip()
        if title and (title.isupper() or title.istitle() or re.match(r"^(?:#+ |\d+(?:\.\d+)*\.? [A-Z])", title)):
            if not chunk.chunk_text.startswith(title) and len(title.split()) <= get_settings().min_chunk_size:
                return title + "\n" + chunk.chunk_text
            break
    return chunk.chunk_text


def build_index(db: Session, project: Project, store: VectorStore):
    index = store.create(embedding_service.dimension)
    rows = db.execute(
        select(DocumentChunk.faiss_id, DocumentChunk.chunk_text, DocumentChunk.start_char, DocumentPage.content)
        .join(DocumentPage, (DocumentChunk.document_id == DocumentPage.document_id)
              & (DocumentChunk.page_number == DocumentPage.page_number))
        .where(DocumentChunk.project_id == project.id)
        .order_by(DocumentChunk.faiss_id)
        .execution_options(yield_per=get_settings().embedding_batch_size)
    )
    with rows:
        for batch in rows.partitions():
            store.add(index, [row.faiss_id for row in batch],
                      embedding_service.embed([embedding_text(row, row.content) for row in batch]))
    return index


def commit_index(db: Session, project: Project, store: VectorStore, index) -> None:
    """Publish under the project lock. Readers rebuild if the published revision never commits."""
    project_id = project.id
    published = False
    try:
        if index is None or not index.ntotal:
            project.vector_revision = None
            store.discard(project_id)
        else:
            project.vector_revision = uuid4()
            db.flush()
            store.save(project_id, project.vector_revision, index)
            published = True
        db.commit()
    except Exception:
        db.rollback()
        if published:
            try:
                store.discard(project_id)
            except OSError:
                logger.exception("Failed to discard an uncommitted index for project %s", project_id)
        store.evict(project_id)
        raise


def rebuild_index(db: Session, project: Project, store: VectorStore):
    index = build_index(db, project, store)
    commit_index(db, project, store, index)
    return index


def index_document(db: Session, project: Project, document: Document, store: VectorStore) -> None:
    """Replace a document's chunks and vectors while the caller holds the project lock."""
    settings = get_settings()
    try:
        size = min(settings.chunk_size, embedding_service.token_limit)
        pages = db.scalars(select(DocumentPage).where(DocumentPage.document_id == document.id)
                           .order_by(DocumentPage.page_number))
        pages = {page.page_number: page for page in pages}
        chunks = [
            chunk
            for page in pages.values()
            for chunk in chunk_page(page, project.id, embedding_service.tokenize, size=size,
                                    overlap=settings.chunk_overlap, minimum=settings.min_chunk_size)
        ]
        if not chunks:
            raise ValueError("The tokenizer found no usable text")
    except Exception as error:
        raise IndexingError("Text chunking failed. Check the embedding model and chunk settings.") from error
    try:
        vectors = embedding_service.embed([embedding_text(chunk, pages[chunk.page_number].content) for chunk in chunks])
    except Exception as error:
        raise IndexingError("Embedding generation failed.") from error

    project_id = project.id
    try:
        index = store.load(project_id, project.vector_revision, embedding_service.dimension)
        if index is None:
            index = build_index(db, project, store)
        previous_ids = list(db.scalars(select(DocumentChunk.faiss_id)
                                      .where(DocumentChunk.document_id == document.id)))
        last_id = db.scalar(select(func.max(DocumentChunk.faiss_id))
                            .where(DocumentChunk.project_id == project_id)) or 0
        ids = list(range(last_id + 1, last_id + 1 + len(chunks)))
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        db.add_all(DocumentChunk(**asdict(chunk), faiss_id=faiss_id) for chunk, faiss_id in zip(chunks, ids))
        store.remove(index, previous_ids)
        store.add(index, ids, vectors)
        document.processing_status = "completed"
        document.processing_error = None
        commit_index(db, project, store, index)
    except Exception as error:
        db.rollback()
        store.evict(project_id)
        raise IndexingError("The document could not be saved to the vector index.") from error
