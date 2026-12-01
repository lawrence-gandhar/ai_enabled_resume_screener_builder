"""ratings only for chosen pairs of CV and requirement"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"


def _columns() -> list:
    return [sa.Column("status", sa.String(20), nullable=False),
            sa.Column("error_code", sa.String(50), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False)]


def _owner(column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], ondelete="CASCADE",
                                   name=f"fk_rating_state_{column}")


def upgrade() -> None:
    # Nobody chose the pairs behind earlier scores; choosing them again reuses the saved answers.
    op.execute("DELETE FROM rating")
    op.drop_table("rating_state")
    op.create_table(
        "rating_state", sa.Column("id", sa.String(32), nullable=False),
        sa.Column("requirement_id", sa.String(32), nullable=False),
        sa.Column("resume_id", sa.String(32), nullable=False), *_columns(),
        _owner("requirement_id", "requirement"), _owner("resume_id", "resume"),
        sa.PrimaryKeyConstraint("id", name="pk_rating_state"),
        sa.UniqueConstraint("requirement_id", "resume_id", name="uq_rating_state_pair"))
    for column in ("requirement_id", "resume_id"):
        op.create_index(f"ix_rating_state_{column}", "rating_state", [column])


def downgrade() -> None:
    op.drop_table("rating_state")
    op.create_table("rating_state", sa.Column("id", sa.String(32), nullable=False), *_columns(),
                    _owner("id", "resume"), sa.PrimaryKeyConstraint("id", name="pk_rating_state"))
