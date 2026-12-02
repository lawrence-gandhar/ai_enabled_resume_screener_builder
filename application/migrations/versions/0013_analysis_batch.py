"""analysis batches"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def _time(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table("analysis_batch", _text("id"), _text("kind"), sa.Column("requirement_ids", sa.JSON(), nullable=False),
                    sa.Column("resume_ids", sa.JSON(), nullable=False), _text("status"),
                    sa.Column("paused", sa.Boolean(), nullable=False), sa.Column("done", sa.Integer(), nullable=False),
                    sa.Column("failed", sa.Integer(), nullable=False), _time("created_at"), _time("updated_at"),
                    _time("finished_at", nullable=True), sa.PrimaryKeyConstraint("id", name="pk_analysis_batch"))


def downgrade() -> None:
    op.drop_table("analysis_batch")
