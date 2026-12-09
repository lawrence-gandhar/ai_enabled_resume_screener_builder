"""academy: the record of a PDF imported into a course"""

import sqlalchemy as sa
from alembic import op

revision = "0030"
down_revision = "0029"


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def _number(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), nullable=False)


def upgrade() -> None:
    op.create_table("academy_import", _text("id"), _text("course_id"), _text("owner_id"), _text("who"), _text("filename"),
                    _text("status"), _text("error_code"), _number("topics"), _number("lessons"), _number("plain"),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
                    sa.ForeignKeyConstraint(["course_id"], ["academy_course.id"],
                                            name="fk_academy_import_course_id_academy_course", ondelete="CASCADE"),
                    sa.PrimaryKeyConstraint("id", name="pk_academy_import"))
    op.create_index("ix_academy_import_course_id", "academy_import", ["course_id"])


def downgrade() -> None:
    op.drop_index("ix_academy_import_course_id", table_name="academy_import")
    op.drop_table("academy_import")
