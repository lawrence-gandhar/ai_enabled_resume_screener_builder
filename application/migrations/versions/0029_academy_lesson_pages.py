"""academy: lesson pages made of blocks, with their resource links and pictures"""

import html
import json
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0029"
down_revision = "0028"


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def blocks(note: str, resource_id: str) -> str:
    """An old lesson's note and resource as page content."""
    found = [{"type": "paragraph", "data": {"text": html.escape(part).replace("\n", "<br>")}}
             for part in note.replace("\r\n", "\n").split("\n\n") if part.strip()]
    if resource_id:
        found.append({"type": "resource", "data": {"resource_id": resource_id}})
    return json.dumps({"blocks": found}) if found else ""


def upgrade() -> None:
    op.create_table("academy_lesson_resource", _text("id"), _text("lesson_id"), _text("resource_id"),
                    sa.ForeignKeyConstraint(["lesson_id"], ["academy_lesson.id"],
                                            name="fk_academy_lesson_resource_lesson_id_academy_lesson",
                                            ondelete="CASCADE"),
                    sa.PrimaryKeyConstraint("id", name="pk_academy_lesson_resource"))
    op.create_index("ix_academy_lesson_resource_lesson_id", "academy_lesson_resource", ["lesson_id"])
    op.create_index("ix_academy_lesson_resource_resource_id", "academy_lesson_resource", ["resource_id"])
    op.create_table("academy_image", _text("id"), _text("course_id"), _text("content_type"),
                    sa.PrimaryKeyConstraint("id", name="pk_academy_image"))
    op.create_index("ix_academy_image_course_id", "academy_image", ["course_id"])
    op.add_column("academy_lesson", sa.Column("content", sa.Text(), nullable=False, server_default=""))
    connection = op.get_bind()
    rows = connection.execute(sa.text("SELECT id, note, resource_id FROM academy_lesson")).fetchall()
    for lesson_id, note, resource_id in rows:
        connection.execute(sa.text("UPDATE academy_lesson SET content = :content WHERE id = :id"),
                           {"content": blocks(note, resource_id), "id": lesson_id})
        if resource_id:
            connection.execute(sa.text("INSERT INTO academy_lesson_resource (id, lesson_id, resource_id) "
                                       "VALUES (:id, :lesson, :resource)"),
                               {"id": uuid.uuid4().hex, "lesson": lesson_id, "resource": resource_id})
    with op.batch_alter_table("academy_lesson") as batch:
        batch.alter_column("content", server_default=None)
        batch.drop_column("note")
        batch.drop_column("resource_id")


def downgrade() -> None:
    """The pages' content is lost: the old note and resource come back empty."""
    with op.batch_alter_table("academy_lesson") as batch:
        batch.add_column(sa.Column("note", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("resource_id", sa.Text(), nullable=False, server_default=""))
        batch.drop_column("content")
    op.drop_table("academy_image")
    op.drop_table("academy_lesson_resource")
