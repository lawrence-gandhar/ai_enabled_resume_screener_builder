"""every table keeps its UUID as `uuid` (unique) and gets an integer `id` as its primary key

The old text `id` is renamed `uuid`: it stays unique and is still what the foreign keys point at, but it is no
longer the primary key. A new integer `id` takes over as the primary key, numbered in creation order for the rows
that exist and by the database for new ones. Nothing is dropped, so the UUIDs in links and sessions stay valid.
"""

import re

import sqlalchemy as sa
from alembic import op
from sqlalchemy import text

revision = "0031"
down_revision = "0030"

TABLES = [
    "academy_category", "academy_course", "academy_course_reviewer", "academy_course_status",
    "academy_enrolment", "academy_image", "academy_import", "academy_lesson", "academy_lesson_progress",
    "academy_lesson_resource", "academy_rating", "academy_resource", "academy_review_event",
    "academy_status_transition", "academy_topic", "analysis_batch", "batch_item", "criterion_answer",
    "document_chunk", "document_requirement", "interview_assignment", "interview_attempt",
    "interview_attempt_question", "interview_document", "interview_participant", "interview_question",
    "interview_test", "person", "person_certification", "person_education", "person_experience",
    "person_project", "person_section", "person_skill", "question_run", "rating", "rating_state",
    "requirement", "resume", "resume_chunk", "setting_snapshot", "staff_document_visible", "tailored_cv",
]


def _foreign_keys(tables: list[str]) -> list[tuple[str, str, str]]:
    """(table, name, definition) of every foreign key that points at one of the tables."""
    rows = op.get_bind().execute(text(
        "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE contype = 'f' AND confrelid::regclass::text = ANY(:tables)"), {"tables": tables})
    return [(table, name, definition) for table, name, definition in rows]


def _retarget(definition: str, old: str, new: str) -> str:
    return re.sub(rf"(REFERENCES \S+)\({old}\)", rf"\1({new})", definition)


def _primary_key(table: str) -> str:
    return op.get_bind().execute(text(
        "SELECT conname FROM pg_constraint WHERE contype = 'p' AND conrelid = CAST(:t AS regclass)"),
        {"t": table}).scalar_one()


def _has(table: str, column: str) -> bool:
    return bool(op.get_bind().execute(text(
        "SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' AND table_name = :t AND column_name = :c"),
        {"t": table, "c": column}).first())


def _rebuild_for_sqlite(table: str, up: bool) -> None:
    """SQLite cannot change a primary key in place, so each table is rebuilt and its rows copied. Tests only.

    Up: `id` (text) becomes `uuid`, and a new integer `id` is the primary key. Down: the reverse."""
    bind = op.get_bind()
    old = sa.Table(table, sa.MetaData(), autoload_with=bind)
    src, dst = ("id", "uuid") if up else ("uuid", "id")
    kept = [c for c in old.columns if up or c.name != "id"]  # going down, the integer id is dropped
    rename = lambda name: dst if name == src else name  # noqa: E731
    meta = sa.MetaData()

    def known(element: sa.ForeignKey) -> str:
        """The target, with a stand-in for its table so SQLAlchemy can write the foreign key (it is not created)."""
        referred, column = element.target_fullname.split(".")
        column = dst if referred in TABLES and column == src else column
        stand_in = meta.tables.get(referred)
        if stand_in is None:
            stand_in = sa.Table(referred, meta)
        if column not in stand_in.c:
            stand_in.append_column(sa.Column(column, sa.Text()))
        return f"{referred}.{column}"

    parts: list = [sa.Column(rename(c.name), c.type, nullable=c.nullable, server_default=c.server_default)
                   for c in kept]
    if up:
        parts.append(sa.Column("id", sa.Integer()))
        parts.append(sa.UniqueConstraint("uuid", name=f"uq_{table}_uuid"))
    parts += [sa.UniqueConstraint(*[rename(c.name) for c in u.columns], name=u.name)
              for u in old.constraints if isinstance(u, sa.UniqueConstraint) and u.name != f"uq_{table}_uuid"]
    parts += [sa.ForeignKeyConstraint([rename(c.name) for c in fk.columns], [known(e) for e in fk.elements],
                                      name=fk.name, ondelete=fk.ondelete) for fk in old.foreign_key_constraints]
    parts.append(sa.PrimaryKeyConstraint("id", name=f"pk_{table}"))
    new = sa.Table(f"_new_{table}", meta, *parts)
    new.create(bind)
    names = [c.name for c in kept]
    quote = lambda items: ", ".join(f'"{n}"' for n in items)  # noqa: E731  (a column may be named like a keyword)
    number = ""
    if up:
        number = ", ROW_NUMBER() OVER (ORDER BY " + ("created_at, id" if "created_at" in old.columns else "id") + ")"
    op.execute(f'INSERT INTO "_new_{table}" ({quote(rename(n) for n in names)}{", id" if up else ""}) '
               f'SELECT {quote(names)}{number} FROM "{table}"')
    indexes = [(ix.name, [rename(c.name) for c in ix.columns], ix.unique) for ix in old.indexes]
    op.execute(f'DROP TABLE "{table}"')
    op.execute(f'ALTER TABLE "_new_{table}" RENAME TO "{table}"')
    for name, columns, unique in indexes:
        op.create_index(name, table, columns, unique=unique)


def upgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        for table in TABLES:
            _rebuild_for_sqlite(table, up=True)
        return
    keys = _foreign_keys(TABLES)
    for table, name, _ in keys:
        op.execute(f'ALTER TABLE "{table}" DROP CONSTRAINT "{name}"')
    for table in TABLES:
        op.execute(f'ALTER TABLE "{table}" DROP CONSTRAINT "{_primary_key(table)}"')
        op.execute(f'ALTER TABLE "{table}" RENAME COLUMN id TO uuid')
        op.execute(f'ALTER TABLE "{table}" ADD CONSTRAINT "uq_{table}_uuid" UNIQUE (uuid)')
        op.execute(f'ALTER TABLE "{table}" ADD COLUMN id integer')
        order = "created_at, uuid" if _has(table, "created_at") else "uuid"
        op.execute(f'UPDATE "{table}" t SET id = n.rn FROM '
                   f'(SELECT uuid, row_number() OVER (ORDER BY {order}) AS rn FROM "{table}") n WHERE t.uuid = n.uuid')
        start = op.get_bind().execute(text(f'SELECT COALESCE(MAX(id), 0) + 1 FROM "{table}"')).scalar_one()
        op.execute(f'ALTER TABLE "{table}" ALTER COLUMN id SET NOT NULL')
        op.execute(f'ALTER TABLE "{table}" ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (START WITH {start})')
        op.execute(f'ALTER TABLE "{table}" ADD CONSTRAINT "pk_{table}" PRIMARY KEY (id)')
    for table, name, definition in keys:
        op.execute(f'ALTER TABLE "{table}" ADD CONSTRAINT "{name}" {_retarget(definition, "id", "uuid")}')


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        for table in TABLES:
            _rebuild_for_sqlite(table, up=False)
        return
    keys = _foreign_keys(TABLES)
    for table, name, _ in keys:
        op.execute(f'ALTER TABLE "{table}" DROP CONSTRAINT "{name}"')
    for table in TABLES:
        op.execute(f'ALTER TABLE "{table}" DROP CONSTRAINT "pk_{table}"')
        op.execute(f'ALTER TABLE "{table}" DROP COLUMN id')
        op.execute(f'ALTER TABLE "{table}" DROP CONSTRAINT "uq_{table}_uuid"')
        op.execute(f'ALTER TABLE "{table}" RENAME COLUMN uuid TO id')
        op.execute(f'ALTER TABLE "{table}" ADD CONSTRAINT "pk_{table}" PRIMARY KEY (id)')
    for table, name, definition in keys:
        op.execute(f'ALTER TABLE "{table}" ADD CONSTRAINT "{name}" {_retarget(definition, "uuid", "id")}')
