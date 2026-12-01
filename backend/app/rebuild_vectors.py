"""Rebuild the vector index for a project from its stored text."""

import argparse
from uuid import UUID

from sqlalchemy import select

from app.database import SessionLocal, get_engine
from app.models import Document, DocumentPage, Project
from app.services.document_index import index_document, rebuild_index
from app.services.vector_store import get_vector_store


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id", type=UUID)
    parser.add_argument("--backfill", action="store_true", help="Index extracted documents that have no chunks")
    args = parser.parse_args()
    store = get_vector_store()
    with store.lock(args.project_id), SessionLocal(bind=get_engine()) as db:
        project = db.get(Project, args.project_id)
        if project is None:
            parser.error("Project not found")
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
    print(f"Rebuilt vector index for {args.project_id} with {index.ntotal} chunks.")


if __name__ == "__main__":
    main()
