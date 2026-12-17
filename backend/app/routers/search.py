import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from filelock import Timeout
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.services.hybrid import finalize, fuse, project_index
from app.database import get_db
from app.deps import get_current_user
from app.models import Document, DocumentChunk, Project, User
from app.routers.projects import get_owned_project
from app.schemas.search import SearchRequest, SearchResponse, SearchResult
from app.services.chat_history import validate_selection
from app.services.document_index import rebuild_index
from app.services.embedding_service import embedding_service, query_input
from app.services.vector_store import VectorStore, get_vector_store

router = APIRouter(tags=["search"])
logger = logging.getLogger(__name__)


@router.post("/api/projects/{project_id}/search", response_model=SearchResponse)
def search_project(
    project_id: UUID, payload: SearchRequest, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SearchResponse:
    results = retrieve_project_results(project_id, payload, db, current_user.id)
    return SearchResponse(query=payload.query, results=results)


def retrieve_project_results(
    project_id: UUID, payload: SearchRequest, db: Session, user_id: UUID, *, document_id: UUID | None = None,
) -> list[SearchResult]:
    get_owned_project(project_id, db, user_id)
    db.rollback()
    store = get_vector_store()
    try:
        lock = store.lock(project_id)
        if document_id is not None:
            lock.timeout = 8
        with lock:
            project = get_owned_project(project_id, db, user_id)
            candidates = _search_locked_project(db, project, store, payload, document_id=document_id)
        db.rollback()
        return finalize(payload.query, candidates, payload.top_k, get_settings().rerank_enabled)
    except HTTPException:
        raise
    except Timeout:
        raise HTTPException(status_code=503, detail="The project index is busy. Try again shortly.") from None
    except Exception:
        logger.exception("Semantic search failed for project %s", project_id)
        raise HTTPException(status_code=503, detail="Semantic search is temporarily unavailable") from None
    finally:
        db.rollback()


def _search_locked_project(db: Session, project: Project, store: VectorStore,
                           payload: SearchRequest, *, document_id: UUID | None = None) -> list[SearchResult]:
    project_id = project.id
    ids = [document_id] if document_id is not None else payload.document_ids
    validate_selection(db, project_id, project.user_id, ids)
    if project.vector_revision is None and not db.scalar(
        select(DocumentChunk.id).where(DocumentChunk.project_id == project_id).limit(1)
    ):
        return []
    allowed_ids = None
    if ids is not None:
        allowed_ids = list(db.scalars(select(DocumentChunk.faiss_id).where(
            DocumentChunk.project_id == project_id, DocumentChunk.document_id.in_(ids),
        )))
        if not allowed_ids:
            return []
    query = query_input(payload.query)
    tokens = embedding_service.tokenize(query, add_special_tokens=False, truncation=False)["input_ids"]
    if not tokens or len(tokens) > embedding_service.token_limit:
        raise HTTPException(status_code=422, detail="Enter a query that fits within the embedding model's token limit")
    index = store.load(project_id, project.vector_revision, embedding_service.dimension)
    if index is None:
        index = rebuild_index(db, project, store)
    limit = max(20, payload.top_k)
    vector = embedding_service.embed([query])
    hits = store.search(index, vector, limit, allowed_ids=allowed_ids)
    keys = fuse(hits, payload.query, project_index(db, project, ids), limit)
    if not keys:
        return []
    scores = dict(hits)
    # A lexical hit outside FAISS top-N still displays cosine similarity, never a fusion score.
    for key in keys:
        if key not in scores:
            scores[key] = float((vector[0] @ index.reconstruct(key)).clip(-1, 1))
    chunks_query = (
        select(DocumentChunk, Document.original_filename)
        .join(DocumentChunk.document)
        .where(DocumentChunk.project_id == project_id, DocumentChunk.faiss_id.in_(keys))
    )
    if ids is not None:
        chunks_query = chunks_query.where(DocumentChunk.document_id.in_(ids))
    rows = db.execute(chunks_query)
    chunks = {chunk.faiss_id: (chunk, filename) for chunk, filename in rows}
    results = []
    for key in keys:
        if key in chunks:
            chunk, filename = chunks[key]
            results.append(SearchResult(
                chunk_id=chunk.id, document_id=chunk.document_id, document_name=filename,
                start_char=chunk.start_char, end_char=chunk.end_char,
                label_kind={"pptx": "slide", "txt": "section", "docx": "section"}.get(
                    filename.rsplit(".", 1)[-1].lower(), "page"),
                page_number=chunk.page_number, chunk_text=chunk.chunk_text, similarity_score=scores[key],
            ))
    return results
