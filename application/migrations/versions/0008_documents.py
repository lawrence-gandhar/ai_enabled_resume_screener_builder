"""interview documents, their pieces and the requirements they are linked to"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "0008"
down_revision = "0007"


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def _number(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), nullable=False)


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def _owner(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["document_id"], ["interview_document.id"], ondelete="CASCADE",
                                   name=f"fk_{table}_document_id")


def _table(name: str, *items, indexed: tuple[str, ...] = ()) -> None:
    op.create_table(name, _text("id"), *items, sa.PrimaryKeyConstraint("id", name=f"pk_{name}"))
    for column in indexed:
        op.create_index(f"ix_{name}_{column}", name, [column])


def upgrade() -> None:
    _table("interview_document", _text("filename"), _text("sha256"), _number("size"), _text("status"),
           _text("error_code"), _number("page_count"), _text("vector_model"), _time("created_at"),
           _time("updated_at"), sa.UniqueConstraint("sha256", name="uq_interview_document_sha256"))
    _table("document_chunk", _text("document_id"), _number("position"), _text("content"), _text("model"),
           sa.Column("embedding", Vector(768), nullable=True), _owner("document_chunk"), indexed=("document_id",))
    _table("document_requirement", _text("document_id"), _text("requirement_id"), _owner("document_requirement"),
           sa.UniqueConstraint("document_id", "requirement_id", name="uq_document_requirement_pair"),
           indexed=("document_id", "requirement_id"))


def downgrade() -> None:
    for name in ("document_requirement", "document_chunk", "interview_document"):
        op.drop_table(name)
