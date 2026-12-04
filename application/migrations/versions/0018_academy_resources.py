"""academy: resources (files and links)"""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    op.create_table("academy_resource", _text("id"), _text("owner_id"), _text("kind"), _text("title"),
                    _text("description"), _text("url"), _text("filename"),
                    sa.Column("size", sa.Integer(), nullable=False), sa.Column("shared", sa.Boolean(), nullable=False),
                    _time("created_at"), _time("updated_at"),
                    sa.PrimaryKeyConstraint("id", name="pk_academy_resource"))
    op.create_index("ix_academy_resource_owner_id", "academy_resource", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_academy_resource_owner_id", table_name="academy_resource")
    op.drop_table("academy_resource")
