"""what each CV of a batch is doing"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "batch_item", _text("id"), _text("batch_id"), _text("resume_id"), _text("step"), _text("state"),
        sa.Column("attempt", sa.Integer(), nullable=False), _text("error_code"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["analysis_batch.id"], name="fk_batch_item_batch_id_analysis_batch",
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_batch_item"),
        sa.UniqueConstraint("batch_id", "resume_id", name="uq_batch_item"))
    op.create_index("ix_batch_item_batch_id", "batch_item", ["batch_id"])


def downgrade() -> None:
    op.drop_index("ix_batch_item_batch_id", table_name="batch_item")
    op.drop_table("batch_item")
