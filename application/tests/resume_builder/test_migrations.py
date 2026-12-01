"""Upgrading a database that already holds data."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

APPLICATION = Path(__file__).parents[2]


@pytest.fixture
def database(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path}/migrated.db"
    monkeypatch.setenv("DATABASE_URL", url)
    engine = create_engine(url)
    yield engine
    engine.dispose()


def migrate(revision: str, down: bool = False) -> None:
    (command.downgrade if down else command.upgrade)(Config(str(APPLICATION / "alembic.ini")), revision)


def add_resume(connection, number: int, name: str, email: str) -> None:
    connection.execute(text(
        "INSERT INTO resume (id, filename, sha256, size, status, error_code, candidate_name, candidate_email, "
        "text, page_count, created_at, updated_at) VALUES (:id, :file, :id, 1, 'ready', '', :name, :email, "
        "'', 1, :at, :at)"),
        {"id": str(number) * 32, "file": f"{'abcd'[number - 1]}.pdf", "name": name, "email": email,
         "at": f"2026-01-0{number} 00:00:00"})


def test_migration_gives_each_existing_resume_a_person(database):
    migrate("0003")
    with database.begin() as connection:
        add_resume(connection, 1, "Asha", "A@x.com")
        add_resume(connection, 2, "Asha", "a@x.com")
        add_resume(connection, 3, "Ben", "")
        add_resume(connection, 4, "", "")
    migrate("head")
    with database.connect() as connection:
        rows = connection.execute(text(
            "SELECT r.filename, p.id, p.name, p.email, p.locked FROM resume r JOIN person p ON p.id = r.person_id "
            "ORDER BY r.filename")).all()
        count = connection.execute(text("SELECT count(*) FROM person")).scalar_one()
    assert count == 3 and len(rows) == 4
    a, b, c, d = rows
    assert a.id == b.id and a.email == "a@x.com"
    assert c.email is None and d.email is None and c.id != d.id
    assert d.name == "d.pdf" and "name" not in d.locked
    assert "name" in c.locked
    migrate("0003", down=True)
    with database.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM resume")).scalar_one() == 4


def test_migrated_tables_match_the_models(database):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from service_kit.db import Base

    from app.modules.resume_builder import models  # noqa: F401

    migrate("head")
    with database.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    changed = [d for d in differences if isinstance(d, tuple) and d[0] in
               ("add_table", "remove_table", "add_column", "remove_column")
               and "audit" not in str(d[:3]) and "connection" not in str(d[:3])]
    assert changed == []


def test_person_tables_allow_the_same_empty_values_as_the_models(database):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from service_kit.db import Base

    from app.modules.resume_builder import models  # noqa: F401

    migrate("head")
    with database.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    changed = [(change[2], change[3]) for group in differences if isinstance(group, list) for change in group
               if change[0] == "modify_nullable" and change[2].startswith("person")]
    assert changed == []


def test_existing_requirements_get_the_default_pass_score(database):
    migrate("0004")
    with database.begin() as connection:
        connection.execute(text(
            "INSERT INTO requirement (id, title, description, must_have, nice_to_have, created_at, updated_at) "
            "VALUES (:id, 'Dev', '', '[]', '[]', :at, :at)"), {"id": "r" * 32, "at": "2026-01-01 00:00:00"})
    migrate("head")
    with database.connect() as connection:
        assert connection.execute(text("SELECT pass_score FROM requirement")).scalar_one() == 7
    migrate("0004", down=True)
