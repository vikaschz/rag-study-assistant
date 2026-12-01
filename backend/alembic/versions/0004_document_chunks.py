"""Store page-level chunks and track each project's vector index revision."""

import sqlalchemy as sa
from alembic import op

revision = "0004_document_chunks"
down_revision = "0003_document_pages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("vector_revision", sa.Uuid()))
    op.create_unique_constraint("uq_documents_id_project_id", "documents", ["id", "project_id"])
    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("chunk_text", sa.Text(), nullable=False),
        sa.Column("start_char", sa.Integer(), nullable=False),
        sa.Column("end_char", sa.Integer(), nullable=False),
        sa.Column("faiss_id", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id", "project_id"], ["documents.id", "documents.project_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["document_id", "page_number"], ["document_pages.document_id", "document_pages.page_number"],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("document_id", "page_number", "chunk_index", name="uq_document_chunks_page_index"),
        sa.UniqueConstraint("project_id", "faiss_id", name="uq_document_chunks_project_faiss_id"),
        sa.CheckConstraint("chunk_index >= 0 AND start_char >= 0 AND end_char > start_char",
                           name="ck_document_chunks_offsets"),
    )


def downgrade() -> None:
    op.drop_table("document_chunks")
    op.drop_constraint("uq_documents_id_project_id", "documents", type_="unique")
    op.drop_column("projects", "vector_revision")
