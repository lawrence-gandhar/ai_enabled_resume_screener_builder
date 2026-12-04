"""academy: course categories and configurable course statuses replace the status text"""

import uuid

import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"

# key, label, tone, sort, in_catalog, author_can_edit, is_initial (a copy: migrations never import app code)
STATUSES = (
    ("draft", "Draft", "neutral", 10, False, True, True),
    ("submitted", "Submitted", "warning", 20, False, False, False),
    ("in_review", "In review", "warning", 30, False, False, False),
    ("changes_requested", "Changes requested", "danger", 40, False, True, False),
    ("on_hold", "On hold", "neutral", 50, False, False, False),
    ("approved", "Approved", "success", 60, True, True, False),
    ("unpublished", "Unpublished", "neutral", 70, False, True, False),
)


def upgrade() -> None:
    category = op.create_table(
        "academy_category",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("parent_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("sort", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_academy_category")),
    )
    op.create_index(op.f("ix_academy_category_parent_id"), "academy_category", ["parent_id"])
    status = op.create_table(
        "academy_course_status",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("tone", sa.Text(), nullable=False),
        sa.Column("sort", sa.Integer(), nullable=False),
        sa.Column("in_catalog", sa.Boolean(), nullable=False),
        sa.Column("author_can_edit", sa.Boolean(), nullable=False),
        sa.Column("is_initial", sa.Boolean(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_academy_course_status")),
        sa.UniqueConstraint("key", name=op.f("uq_academy_course_status_key")),
    )
    ids = {key: uuid.uuid4().hex for key, *_ in STATUSES}
    op.bulk_insert(status, [
        {"id": ids[key], "key": key, "label": label, "tone": tone, "sort": sort, "in_catalog": in_catalog,
         "author_can_edit": author_can_edit, "is_initial": is_initial, "active": True}
        for key, label, tone, sort, in_catalog, author_can_edit, is_initial in STATUSES])
    general = uuid.uuid4().hex
    op.bulk_insert(category, [{"id": general, "parent_id": "", "name": "General", "active": True, "sort": 0}])
    with op.batch_alter_table("academy_course") as course:
        course.add_column(sa.Column("category_id", sa.Text(), nullable=False, server_default=""))
        course.add_column(sa.Column("status_id", sa.Text(), nullable=False, server_default=""))
    connection = op.get_bind()
    update = sa.text("UPDATE academy_course SET status_id = :status_id, category_id = :category_id"
                     " WHERE status = :old AND locked = :locked")
    for old, key, locked in (("draft", "draft", False), ("published", "approved", False),
                             ("published", "unpublished", True), ("draft", "unpublished", True)):
        connection.execute(update, {"status_id": ids[key], "category_id": general, "old": old, "locked": locked})
    with op.batch_alter_table("academy_course") as course:
        course.alter_column("status_id", server_default=None)
        course.drop_column("status")


def downgrade() -> None:
    with op.batch_alter_table("academy_course") as course:
        course.add_column(sa.Column("status", sa.Text(), nullable=False, server_default="draft"))
    connection = op.get_bind()
    connection.execute(sa.text(
        "UPDATE academy_course SET status = 'published' WHERE status_id IN"
        " (SELECT id FROM academy_course_status WHERE key = 'approved')"))
    with op.batch_alter_table("academy_course") as course:
        course.alter_column("status", server_default=None)
        course.drop_column("category_id")
        course.drop_column("status_id")
    op.drop_table("academy_course_status")
    op.drop_index(op.f("ix_academy_category_parent_id"), table_name="academy_category")
    op.drop_table("academy_category")
