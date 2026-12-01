"""people and their profiles; existing resumes get a person"""

from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def _text(name: str, length: int) -> sa.Column:
    return sa.Column(name, sa.String(length), nullable=False)


def _long(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def _json(name: str) -> sa.Column:
    return sa.Column(name, sa.JSON(), nullable=False)


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


# Columns of each detail table beyond the ones they all share.
ITEMS = {
    "person_skill": lambda: (_text("name", 200), _text("category", 100), _text("years", 20)),
    "person_experience": lambda: (_text("title", 200), _text("employer", 200), _text("start", 50),
                                  _text("end", 50), _json("highlights")),
    "person_education": lambda: (_text("qualification", 250), _text("institution", 250), _text("year", 50)),
    "person_certification": lambda: (_text("name", 250), _text("issuer", 200), _text("year", 50)),
    "person_project": lambda: (_text("name", 250), _long("description"), _json("highlights"), _json("technologies")),
    "person_section": lambda: (_text("heading", 150), _long("entry")),
}


def _item_table(name: str, columns: tuple) -> None:
    op.create_table(
        name, sa.Column("id", sa.String(32), nullable=False), _text("person_id", 32),
        sa.Column("resume_id", sa.String(32), nullable=True), _text("origin", 2), _text("key", 500),
        _text("replaces", 500), sa.Column("hidden", sa.Boolean(), nullable=False), _text("added_by", 150),
        _time("created_at"), _time("updated_at"), *columns,
        sa.PrimaryKeyConstraint("id", name=f"pk_{name}"),
        sa.ForeignKeyConstraint(["person_id"], ["person.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resume_id"], ["resume.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("person_id", "key", name=f"uq_{name}_person_key"))
    for column in ("person_id", "resume_id"):
        op.create_index(f"ix_{name}_{column}", name, [column])


def _people_for_existing_resumes() -> None:
    """One person per email, newest resume naming them; resumes without an email stay separate."""
    connection = op.get_bind()
    person = sa.table(
        "person", sa.column("id"), sa.column("name"), sa.column("email"), sa.column("phone"), sa.column("location"),
        sa.column("links", sa.JSON()), sa.column("headline"), sa.column("summary"),
        sa.column("locked", sa.JSON()), sa.column("other_emails", sa.JSON()), sa.column("profile_version"),
        sa.column("created_at", sa.DateTime(timezone=True)), sa.column("updated_at", sa.DateTime(timezone=True)))
    resumes = connection.execute(sa.text(
        "SELECT id, filename, candidate_name, candidate_email FROM resume ORDER BY created_at DESC")).all()
    by_email: dict[str, str] = {}
    moment = datetime.now(UTC)
    for resume in resumes:
        email = resume.candidate_email.strip().lower()
        person_id = by_email.get(email)
        if person_id is None:
            person_id = uuid4().hex
            if email:
                by_email[email] = person_id
            name = resume.candidate_name.strip()
            # A name read or corrected before is kept when the CV is read again.
            connection.execute(person.insert().values(
                id=person_id, name=name or resume.filename[:150], email=email or None, phone="", location="",
                links=[], headline="", summary="", locked=["name"] if name else [], other_emails=[],
                profile_version=0, created_at=moment, updated_at=moment))
        connection.execute(sa.text("UPDATE resume SET person_id = :person WHERE id = :resume"),
                           {"person": person_id, "resume": resume.id})


def upgrade() -> None:
    op.create_table(
        "person", sa.Column("id", sa.String(32), nullable=False), _text("name", 150),
        sa.Column("email", sa.String(200), nullable=True), _text("phone", 50), _text("location", 150),
        _json("links"), _text("headline", 200), _long("summary"), _json("locked"), _json("other_emails"),
        sa.Column("profile_version", sa.Integer(), nullable=False), _time("created_at"), _time("updated_at"),
        sa.PrimaryKeyConstraint("id", name="pk_person"), sa.UniqueConstraint("email", name="uq_person_email"))
    with op.batch_alter_table("resume") as resume:
        resume.add_column(sa.Column("person_id", sa.String(32), nullable=True))
        resume.add_column(sa.Column("extracted", sa.JSON(), nullable=True))
        resume.add_column(sa.Column("unverified", sa.JSON(), nullable=False, server_default=sa.text("'[]'")))
        resume.create_foreign_key("fk_resume_person_id", "person", ["person_id"], ["id"], ondelete="SET NULL")
        resume.create_index("ix_resume_person_id", ["person_id"])
    for name, columns in ITEMS.items():
        _item_table(name, columns())
    _people_for_existing_resumes()


def downgrade() -> None:
    for name in ITEMS:
        op.drop_table(name)
    with op.batch_alter_table("resume") as resume:
        resume.drop_index("ix_resume_person_id")
        resume.drop_constraint("fk_resume_person_id", type_="foreignkey")
        for column in ("person_id", "extracted", "unverified"):
            resume.drop_column(column)
    op.drop_table("person")
