"""academy: course review tables, optional course dates, and the end of the locked flag"""

import uuid

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"

# action, label, from_key, to_key, role, needs_feedback, sort (a copy: migrations never import app code)
TRANSITIONS = (
    ("submit", "Submit for review", "draft", "submitted", "author", False, 10),
    ("submit", "Submit for review", "changes_requested", "submitted", "author", False, 20),
    ("submit", "Submit for review", "unpublished", "submitted", "author", False, 30),
    ("withdraw", "Withdraw", "submitted", "draft", "author", False, 40),
    ("start_review", "Start review", "submitted", "in_review", "reviewer", False, 50),
    ("approve", "Approve", "submitted", "approved", "reviewer", False, 60),
    ("approve", "Approve", "in_review", "approved", "reviewer", False, 70),
    ("request_changes", "Request changes", "submitted", "changes_requested", "reviewer", True, 80),
    ("request_changes", "Request changes", "in_review", "changes_requested", "reviewer", True, 90),
    ("hold", "Put on hold", "submitted", "on_hold", "reviewer", True, 100),
    ("hold", "Put on hold", "in_review", "on_hold", "reviewer", True, 110),
    ("hold", "Put on hold", "approved", "on_hold", "admin", True, 120),
    ("resume_review", "Resume review", "on_hold", "in_review", "reviewer", False, 130),
    ("unpublish", "Unpublish", "approved", "unpublished", "admin", True, 140),
    ("republish", "Republish", "unpublished", "approved", "admin", False, 150),
)


def upgrade() -> None:
    transition = op.create_table(
        "academy_status_transition",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("from_status_id", sa.Text(), nullable=False),
        sa.Column("to_status_id", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("needs_feedback", sa.Boolean(), nullable=False),
        sa.Column("sort", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_academy_status_transition")),
    )
    op.create_index(op.f("ix_academy_status_transition_from_status_id"), "academy_status_transition",
                    ["from_status_id"])
    op.create_table(
        "academy_review_event",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("course_id", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("from_status_id", sa.Text(), nullable=False),
        sa.Column("to_status_id", sa.Text(), nullable=False),
        sa.Column("feedback", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_academy_review_event")),
    )
    op.create_index(op.f("ix_academy_review_event_course_id"), "academy_review_event", ["course_id"])
    op.create_table(
        "academy_course_reviewer",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("course_id", sa.Text(), nullable=False),
        sa.Column("reviewer_id", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_academy_course_reviewer")),
        sa.UniqueConstraint("course_id", "reviewer_id", name="uq_academy_course_reviewer_course_id_reviewer_id"),
    )
    op.create_index(op.f("ix_academy_course_reviewer_course_id"), "academy_course_reviewer", ["course_id"])
    op.create_index(op.f("ix_academy_course_reviewer_reviewer_id"), "academy_course_reviewer", ["reviewer_id"])
    with op.batch_alter_table("academy_course") as course:
        course.add_column(sa.Column("starts_on", sa.Date(), nullable=True))
        course.add_column(sa.Column("ends_on", sa.Date(), nullable=True))
        course.drop_column("locked")
    connection = op.get_bind()
    ids = {key: id_ for id_, key in connection.execute(sa.text("SELECT id, key FROM academy_course_status")).all()}
    op.bulk_insert(transition, [
        {"id": uuid.uuid4().hex, "action": action, "label": label, "from_status_id": ids[source],
         "to_status_id": ids[target], "role": role, "needs_feedback": feedback, "sort": sort}
        for action, label, source, target, role, feedback, sort in TRANSITIONS])


def downgrade() -> None:
    with op.batch_alter_table("academy_course") as course:
        course.add_column(sa.Column("locked", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.get_bind().execute(sa.text(
        "UPDATE academy_course SET locked = :locked WHERE status_id IN"
        " (SELECT id FROM academy_course_status WHERE key = 'unpublished')"), {"locked": True})
    with op.batch_alter_table("academy_course") as course:
        course.alter_column("locked", server_default=None)
        course.drop_column("starts_on")
        course.drop_column("ends_on")
    op.drop_index(op.f("ix_academy_course_reviewer_reviewer_id"), table_name="academy_course_reviewer")
    op.drop_index(op.f("ix_academy_course_reviewer_course_id"), table_name="academy_course_reviewer")
    op.drop_table("academy_course_reviewer")
    op.drop_index(op.f("ix_academy_review_event_course_id"), table_name="academy_review_event")
    op.drop_table("academy_review_event")
    op.drop_index(op.f("ix_academy_status_transition_from_status_id"), table_name="academy_status_transition")
    op.drop_table("academy_status_transition")
