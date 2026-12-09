"""the whole profile IEMS last sent about a person, kept as JSON"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0033"
down_revision = "0032"


def upgrade() -> None:
    op.create_table(
        "person_iems_profile",
        sa.Column("uuid", sa.Text(), nullable=False),
        sa.Column("person_id", sa.Text(), nullable=False),
        sa.Column("data", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False, autoincrement=True),
        sa.ForeignKeyConstraint(["person_id"], ["person.uuid"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_person_iems_profile"),
        sa.UniqueConstraint("uuid", name="uq_person_iems_profile_uuid"),
        sa.UniqueConstraint("person_id", name="uq_person_iems_profile_person_id"),
    )


def downgrade() -> None:
    op.drop_table("person_iems_profile")
