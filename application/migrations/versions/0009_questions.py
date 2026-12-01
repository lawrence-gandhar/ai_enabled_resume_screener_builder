"""interview questions and the runs that write them"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"


def _text(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=nullable)


def _number(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), nullable=False)


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def _table(name: str, *items, indexed: tuple[str, ...] = ()) -> None:
    op.create_table(name, _text("id"), *items, _time("created_at"), _time("updated_at"),
                    sa.PrimaryKeyConstraint("id", name=f"pk_{name}"))
    for column in indexed:
        op.create_index(f"ix_{name}_{column}", name, [column])


def upgrade() -> None:
    _table("interview_question", _text("requirement_id"), _text("line"), _text("text"), _text("key"),
           sa.Column("options", sa.JSON(), nullable=False), _number("correct"), _number("marks"), _text("status"),
           _text("quote"), _text("passage"), _text("document_id", nullable=True), _text("document_name"),
           sa.UniqueConstraint("requirement_id", "key", name="uq_interview_question_key"),
           indexed=("requirement_id", "document_id"))
    _table("question_run", _text("requirement_id"), _number("requested"), _number("added"), _number("discarded"),
           _text("status"), _text("error_code"), indexed=("requirement_id",))


def downgrade() -> None:
    for name in ("question_run", "interview_question"):
        op.drop_table(name)
