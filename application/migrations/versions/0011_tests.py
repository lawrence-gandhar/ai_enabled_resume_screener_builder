"""test settings, attempts and their questions"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def _number(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Integer(), nullable=nullable)


def _flag(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), nullable=False)


def _time(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _owner(table: str, column: str, parent: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{parent}.id"], ondelete="CASCADE",
                                   name=f"fk_{table}_{column}_{parent}")


def _table(name: str, *items, indexed: tuple[str, ...] = ()) -> None:
    op.create_table(name, _text("id"), *items, sa.PrimaryKeyConstraint("id", name=f"pk_{name}"))
    for column in indexed:
        op.create_index(f"ix_{name}_{column}", name, [column])


def upgrade() -> None:
    _table("interview_test", _text("requirement_id"), _number("question_count"), _number("minutes"),
           _number("pass_rating"), _flag("is_open"), _time("created_at"), _time("updated_at"),
           sa.UniqueConstraint("requirement_id", name="uq_interview_test_requirement_id"))
    _table("interview_attempt", _text("participant_id"), _text("requirement_id"), _text("requirement_title"),
           _number("number"), _number("minutes"), _number("pass_rating"), _time("deadline"), _text("status"),
           _time("submitted_at", True), _number("marks", True), _number("total"), _number("rating_tenths", True),
           _flag("retake_allowed"), _time("created_at"), _time("updated_at"),
           _owner("interview_attempt", "participant_id", "interview_participant"),
           sa.UniqueConstraint("participant_id", "requirement_id", "number", name="uq_interview_attempt_number"),
           indexed=("participant_id", "requirement_id"))
    _table("interview_attempt_question", _text("attempt_id"), _number("position"), _text("text"),
           sa.Column("options", sa.JSON(), nullable=False), _number("correct"), _number("marks"),
           _number("chosen", True), _owner("interview_attempt_question", "attempt_id", "interview_attempt"),
           indexed=("attempt_id",))


def downgrade() -> None:
    for name in ("interview_attempt_question", "interview_attempt", "interview_test"):
        op.drop_table(name)
