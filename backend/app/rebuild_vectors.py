"""Rebuild the vector index for a project from its stored text."""

import argparse
from uuid import UUID

from sqlalchemy import select, delete
from app.services.document_storage import resolve_stored_path
from app.services.document_extractor import extract_document

from app.database import SessionLocal, get_engine
from app.models import Document, DocumentPage, Project
from app.services.document_index import index_document, rebuild_index
from app.services.vector_store import get_vector_store


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id", type=UUID)
    parser.add_argument("--backfill", action="store_true", help="Index extracted documents that have no chunks")
    parser.add_argument("--reprocess", action="store_true", help="Re-extract and replace completed documents")
    args = parser.parse_args()
    failures = []
    if args.reprocess and args.backfill:
        parser.error("Choose either --reprocess or --backfill")
    store = get_vector_store()
    with store.lock(args.project_id), SessionLocal(bind=get_engine()) as db:
        project = db.get(Project, args.project_id)
        if project is None:
            parser.error("Project not found")
        if args.reprocess:
            ids = list(db.scalars(select(Document.id).where(
                Document.project_id == project.id, Document.processing_status == "completed")))
            for key in ids:
                try:
                    document = db.get(Document, key)
                    pages = extract_document(resolve_stored_path(document.file_path), document.file_type)
                    db.execute(delete(DocumentPage).where(DocumentPage.document_id == key))
                    db.add_all(DocumentPage(document_id=key, page_number=p.page_number, content=p.content)
                               for p in pages)
                    # Cascading page deletion invalidates the old FAISS IDs.
                    project.vector_revision = None
                    db.flush()
                    index_document(db, project, document, store)
                except Exception as error:
                    db.rollback()
                    failures.append(key)
                    print(f"Failed {key}: {error}")
        if args.backfill:
            documents = list(db.scalars(
                select(Document).where(
                    Document.project_id == project.id,
                    Document.processing_status.in_(["completed", "failed", "processing"]),
                    Document.pages.any(DocumentPage.content != ""),
                    ~Document.chunks.any(),
                ).order_by(Document.created_at, Document.id)
            ))
            for document in documents:
                index_document(db, project, document, store)
        index = rebuild_index(db, project, store)
    if failures:
        raise SystemExit(f"{len(failures)} documents failed reprocessing")
    print(f"Rebuilt vector index for {args.project_id} with {index.ntotal} chunks.")


if __name__ == "__main__":
    main()
