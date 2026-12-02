"""setting drafts and numbered snapshots"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    op.create_table("setting_draft", _text("id"), _text("value"), _text("sealed_token"), _text("key_id"),
                    sa.Column("from_env", sa.Boolean(), nullable=False), _time("updated_at"), _text("updated_by"),
                    sa.PrimaryKeyConstraint("id", name="pk_setting_draft"))
    op.create_table("setting_snapshot", _text("id"), sa.Column("revision", sa.Integer(), nullable=False),
                    sa.Column("values", sa.JSON(), nullable=False), _time("created_at"), _text("created_by"),
                    sa.PrimaryKeyConstraint("id", name="pk_setting_snapshot"),
                    sa.UniqueConstraint("revision", name="uq_setting_snapshot_revision"))


def downgrade() -> None:
    op.drop_table("setting_snapshot")
    op.drop_table("setting_draft")
