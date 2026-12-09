"""every participant is also on the People list

A participant added from now on is put on the People list by the application. This adds the ones who already
exist, skipping any whose email is already a person's, so nobody appears twice and a CV uploaded later with
the same email still joins them. Going back removes nothing: there is no telling which people came from here.
"""

import sqlalchemy as sa
from alembic import op
from service_kit.columns import new_id, now

revision = "0032"
down_revision = "0031"

PERSON = sa.table(
    "person", sa.column("uuid"), sa.column("name"), sa.column("email"), sa.column("phone"), sa.column("location"),
    sa.column("links", sa.JSON), sa.column("headline"), sa.column("summary"), sa.column("locked", sa.JSON),
    sa.column("other_emails", sa.JSON), sa.column("profile_version"),
    sa.column("created_at", sa.DateTime(timezone=True)), sa.column("updated_at", sa.DateTime(timezone=True)))


def upgrade() -> None:
    bind = op.get_bind()
    known = {email for (email,) in bind.execute(sa.text("SELECT email FROM person WHERE email IS NOT NULL"))}
    for username, name in bind.execute(sa.text("SELECT username, name FROM interview_participant ORDER BY created_at")).all():
        email = username.strip().lower() if "@" in username else None
        if email is not None and email in known:
            continue
        if email is not None:
            known.add(email)
        moment = now()
        bind.execute(PERSON.insert().values(
            uuid=new_id(), name=name.strip(), email=email, phone="", location="", links=[], headline="", summary="",
            locked=[], other_emails=[], profile_version=0, created_at=moment, updated_at=moment))


def downgrade() -> None:
    pass
