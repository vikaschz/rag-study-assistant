import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKeyConstraint, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.database import Base


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "project_id"], ["documents.id", "documents.project_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["document_id", "page_number"], ["document_pages.document_id", "document_pages.page_number"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("document_id", "page_number", "chunk_index", name="uq_document_chunks_page_index"),
        UniqueConstraint("project_id", "faiss_id", name="uq_document_chunks_project_faiss_id"),
        CheckConstraint("chunk_index >= 0 AND start_char >= 0 AND end_char > start_char",
                        name="ck_document_chunks_offsets"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True))
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True))
    page_number: Mapped[int]
    chunk_index: Mapped[int]
    chunk_text: Mapped[str] = mapped_column(Text)
    start_char: Mapped[int]
    end_char: Mapped[int]
    faiss_id: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    document: Mapped["Document"] = relationship(back_populates="chunks")
