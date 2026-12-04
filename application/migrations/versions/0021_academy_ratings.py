"""academy: ratings and comments on courses and resources"""

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    op.create_table("academy_rating", _text("id"), _text("rater_id"), _text("target_kind"), _text("target_id"),
                    sa.Column("stars", sa.Integer(), nullable=False), _text("comment"),
                    _time("created_at"), _time("updated_at"),
                    sa.PrimaryKeyConstraint("id", name="pk_academy_rating"),
                    sa.UniqueConstraint("rater_id", "target_kind", "target_id",
                                        name="uq_academy_rating_rater_id_target_kind_target_id"))
    op.create_index("ix_academy_rating_target_kind_target_id", "academy_rating", ["target_kind", "target_id"])


def downgrade() -> None:
    op.drop_index("ix_academy_rating_target_kind_target_id", table_name="academy_rating")
    op.drop_table("academy_rating")
