"""participants and their assigned tests"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    op.create_table(
        "interview_participant", _text("id"), _text("username"), _text("name"), _text("kind"),
        _text("password_hash"), _text("session_stamp"), sa.Column("enabled", sa.Boolean(), nullable=False),
        _time("created_at"), _time("updated_at"),
        sa.PrimaryKeyConstraint("id", name="pk_interview_participant"),
        sa.UniqueConstraint("username", name="uq_interview_participant_username"),
        sa.UniqueConstraint("session_stamp", name="uq_interview_participant_session_stamp"))
    op.create_table(
        "interview_assignment", _text("id"), _text("participant_id"), _text("requirement_id"), _time("created_at"),
        sa.PrimaryKeyConstraint("id", name="pk_interview_assignment"),
        sa.ForeignKeyConstraint(["participant_id"], ["interview_participant.id"], ondelete="CASCADE",
                                name="fk_interview_assignment_participant_id_interview_participant"),
        sa.UniqueConstraint("participant_id", "requirement_id", name="uq_interview_assignment_pair"))
    for column in ("participant_id", "requirement_id"):
        op.create_index(f"ix_interview_assignment_{column}", "interview_assignment", [column])


def downgrade() -> None:
    for name in ("interview_assignment", "interview_participant"):
        op.drop_table(name)
