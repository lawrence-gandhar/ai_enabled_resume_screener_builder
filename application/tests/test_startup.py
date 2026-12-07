"""A job kind claimed twice stops the web application and the worker before they take work."""

import importlib
import sys
from dataclasses import replace

import pytest
from litestar.stores.memory import MemoryStore

import app.installed
import app.main
from app.config import load_settings
from tests.resume_builder.fakes import RecordingQueue


@pytest.fixture
def clashing_modules(monkeypatch):
    """The real modules, with a second one claiming Resume Builder's `ingest`."""
    real = app.installed.build_modules

    async def handler(_):
        pass

    def build(*args, **kwargs):
        first, *others = real(*args, **kwargs)
        return [replace(first, jobs={"ingest": handler}), *others]

    monkeypatch.setattr(app.installed, "build_modules", build)
    monkeypatch.setattr(app.main, "build_modules", build)


def test_the_web_application_does_not_start(settings_values, clashing_modules):
    with pytest.raises(ValueError, match="ingest"):
        app.main.create_app(load_settings(**settings_values), stores={"sessions": MemoryStore()},
                            queue=RecordingQueue())


@pytest.fixture
def worker_environment(settings_values, monkeypatch):
    for name, value in settings_values.items():
        monkeypatch.setenv(name.upper(), str(value))
    monkeypatch.delitem(sys.modules, "app.worker", raising=False)
    yield
    sys.modules.pop("app.worker", None)


def test_the_worker_does_not_start(worker_environment, clashing_modules):
    with pytest.raises(ValueError, match="ingest"):
        importlib.import_module("app.worker")


def test_the_worker_starts_and_listens_for_the_unchanged_task_name(worker_environment):
    worker = importlib.import_module("app.worker")
    assert "jobs.run" in worker.celery_app.tasks


def test_upgrading_to_head_creates_the_staff_learning_tables_and_source_columns(tmp_path, monkeypatch):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect

    url = f"sqlite:///{tmp_path}/upgraded.db"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
        columns = {c["name"] for c in inspect(engine).get_columns("interview_attempt_question")}
    finally:
        engine.dispose()
    assert "staff_document_visible" in tables and not {"staff_domain", "staff_domain_test"} & tables
    assert {"passage", "quote", "document_id", "document_name"} <= columns


def test_upgrading_to_head_creates_the_academy_resource_table(tmp_path, monkeypatch):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect

    url = f"sqlite:///{tmp_path}/academy.db"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0018")
    engine = create_engine(url)
    try:
        found = inspect(engine)
        columns = {c["name"]: str(c["type"]) for c in found.get_columns("academy_resource")}
        indexed = {tuple(i["column_names"]) for i in found.get_indexes("academy_resource")}
    finally:
        engine.dispose()
    assert set(columns) == {"id", "owner_id", "kind", "title", "description", "url", "filename", "size", "shared",
                            "created_at", "updated_at"}
    text = {"id", "owner_id", "kind", "title", "description", "url", "filename"}
    assert {name for name, kind in columns.items() if kind == "TEXT"} == text
    assert columns["size"] == "INTEGER" and columns["shared"] == "BOOLEAN"
    assert ("owner_id",) in indexed
    command.downgrade(config, "0017")
    engine = create_engine(url)
    try:
        assert "academy_resource" not in inspect(engine).get_table_names()
    finally:
        engine.dispose()


def test_upgrading_to_head_creates_the_academy_course_tables(tmp_path, monkeypatch):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect

    url = f"sqlite:///{tmp_path}/academy.db"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0019")
    engine = create_engine(url)
    try:
        found = inspect(engine)
        course = {c["name"]: str(c["type"]) for c in found.get_columns("academy_course")}
        lesson = {c["name"]: str(c["type"]) for c in found.get_columns("academy_lesson")}
        keys = found.get_foreign_keys("academy_lesson")
        indexed = {tuple(i["column_names"]) for i in found.get_indexes("academy_lesson")}
    finally:
        engine.dispose()
    assert set(course) == {"id", "owner_id", "title", "description", "status", "created_at", "updated_at"}
    assert {n for n, k in course.items() if k == "TEXT"} == {"id", "owner_id", "title", "description", "status"}
    assert set(lesson) == {"id", "course_id", "position", "title", "note", "resource_id"}
    assert {n for n, k in lesson.items() if k == "TEXT"} == {"id", "course_id", "title", "note", "resource_id"}
    assert lesson["position"] == "INTEGER"
    assert [(k["constrained_columns"], k["referred_table"], k["options"].get("ondelete")) for k in keys] == [
        (["course_id"], "academy_course", "CASCADE")]
    assert ("course_id",) in indexed
    command.downgrade(config, "0018")
    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    assert "academy_resource" in tables and not {"academy_course", "academy_lesson"} & tables


def test_upgrading_to_head_creates_the_academy_enrolment_tables(tmp_path, monkeypatch):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect

    url = f"sqlite:///{tmp_path}/academy.db"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0020")
    engine = create_engine(url)
    try:
        found = inspect(engine)
        enrolment = {c["name"]: str(c["type"]) for c in found.get_columns("academy_enrolment")}
        progress = {c["name"]: str(c["type"]) for c in found.get_columns("academy_lesson_progress")}
        enrolment_keys = found.get_foreign_keys("academy_enrolment")
        progress_keys = found.get_foreign_keys("academy_lesson_progress")
        enrolment_unique = {tuple(u["column_names"]) for u in found.get_unique_constraints("academy_enrolment")}
        progress_unique = {tuple(u["column_names"]) for u in found.get_unique_constraints("academy_lesson_progress")}
        enrolment_indexed = {tuple(i["column_names"]) for i in found.get_indexes("academy_enrolment")}
        progress_indexed = {tuple(i["column_names"]) for i in found.get_indexes("academy_lesson_progress")}
    finally:
        engine.dispose()
    assert set(enrolment) == {"id", "learner_id", "course_id", "state", "created_at", "updated_at"}
    assert {n for n, k in enrolment.items() if k == "TEXT"} == {"id", "learner_id", "course_id", "state"}
    assert set(progress) == {"id", "enrolment_id", "lesson_id", "created_at"}
    assert {n for n, k in progress.items() if k == "TEXT"} == {"id", "enrolment_id", "lesson_id"}
    assert [(k["constrained_columns"], k["referred_table"], k["options"].get("ondelete")) for k in enrolment_keys] == [
        (["course_id"], "academy_course", "CASCADE")]
    assert [(k["constrained_columns"], k["referred_table"], k["options"].get("ondelete")) for k in progress_keys] == [
        (["enrolment_id"], "academy_enrolment", "CASCADE")]
    assert enrolment_unique == {("learner_id", "course_id")}
    assert progress_unique == {("enrolment_id", "lesson_id")}
    assert ("learner_id",) in enrolment_indexed and ("course_id",) in enrolment_indexed
    assert ("enrolment_id",) in progress_indexed
    command.downgrade(config, "0019")
    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    assert "academy_course" in tables and not {"academy_enrolment", "academy_lesson_progress"} & tables


def test_upgrading_to_head_creates_the_academy_rating_table(tmp_path, monkeypatch):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect

    url = f"sqlite:///{tmp_path}/academy.db"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0021")
    engine = create_engine(url)
    try:
        found = inspect(engine)
        rating = {c["name"]: str(c["type"]) for c in found.get_columns("academy_rating")}
        unique = {tuple(u["column_names"]) for u in found.get_unique_constraints("academy_rating")}
        indexed = {tuple(i["column_names"]) for i in found.get_indexes("academy_rating")}
    finally:
        engine.dispose()
    assert set(rating) == {"id", "rater_id", "target_kind", "target_id", "stars", "comment", "created_at",
                           "updated_at"}
    assert {n for n, k in rating.items() if k == "TEXT"} == {"id", "rater_id", "target_kind", "target_id", "comment"}
    assert rating["stars"] == "INTEGER"
    assert unique == {("rater_id", "target_kind", "target_id")}
    assert ("target_kind", "target_id") in indexed
    command.downgrade(config, "0020")
    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    assert "academy_enrolment" in tables and "academy_rating" not in tables


def test_upgrading_to_head_adds_the_academy_course_locked_column(tmp_path, monkeypatch):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect, text

    url = f"sqlite:///{tmp_path}/academy.db"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0021")
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO academy_course (id, owner_id, title, description, status, created_at,"
                                    " updated_at) VALUES ('c1', 'o', 'T', '', 'published', '2026-01-01', '2026-01-01')"))
    finally:
        engine.dispose()
    command.upgrade(config, "0022")
    engine = create_engine(url)
    try:
        columns = {c["name"]: c for c in inspect(engine).get_columns("academy_course")}
        with engine.connect() as connection:
            locked = connection.execute(text("SELECT locked FROM academy_course")).scalar()
    finally:
        engine.dispose()
    assert "locked" in columns and not columns["locked"]["nullable"]
    assert not locked
    command.downgrade(config, "0021")
    engine = create_engine(url)
    try:
        columns = {c["name"] for c in inspect(engine).get_columns("academy_course")}
    finally:
        engine.dispose()
    assert "locked" not in columns and "status" in columns


def _course_rows(url, query):
    from sqlalchemy import create_engine, text

    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return connection.execute(text(query)).all()
    finally:
        engine.dispose()


def _config_at_0022(tmp_path, monkeypatch):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    url = f"sqlite:///{tmp_path}/academy.db"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0022")
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            for cid, status, locked in (("c1", "draft", 0), ("c2", "published", 0), ("c3", "published", 1)):
                connection.execute(text(
                    "INSERT INTO academy_course (id, owner_id, title, description, status, locked, created_at,"
                    f" updated_at) VALUES ('{cid}', 'o', 'T', '', '{status}', {locked}, '2026-01-01', '2026-01-01')"))
    finally:
        engine.dispose()
    return url, config


def test_upgrading_to_head_adds_categories_and_statuses_and_maps_courses(tmp_path, monkeypatch):
    from alembic import command
    from sqlalchemy import create_engine, inspect

    from app.modules.academy.statuses.seed import SEED_STATUSES

    url, config = _config_at_0022(tmp_path, monkeypatch)
    command.upgrade(config, "0023")
    statuses = {r[0]: r[1] for r in _course_rows(url, "SELECT key, id FROM academy_course_status")}
    categories = _course_rows(url, "SELECT id, name, parent_id FROM academy_category")
    courses = {r[0]: r[1:] for r in _course_rows(url, "SELECT id, status_id, category_id, locked FROM academy_course")}
    engine = create_engine(url)
    try:
        columns = {c["name"] for c in inspect(engine).get_columns("academy_course")}
    finally:
        engine.dispose()
    assert set(statuses) == {row[0] for row in SEED_STATUSES}
    assert [(c[1], c[2]) for c in categories] == [("General", "")]
    general = categories[0][0]
    assert courses["c1"] == (statuses["draft"], general, 0)
    assert courses["c2"] == (statuses["approved"], general, 0)
    assert courses["c3"] == (statuses["unpublished"], general, 1)
    assert "status" not in columns and {"status_id", "category_id"} <= columns


def test_downgrading_to_0022_restores_the_status_text(tmp_path, monkeypatch):
    from alembic import command

    url, config = _config_at_0022(tmp_path, monkeypatch)
    command.upgrade(config, "0023")
    command.downgrade(config, "0022")
    rows = {r[0]: r[1:] for r in _course_rows(url, "SELECT id, status, locked FROM academy_course")}
    assert rows == {"c1": ("draft", 0), "c2": ("published", 0), "c3": ("draft", 1)}


def test_migration_seed_matches_the_app_seed():
    import importlib.util
    from pathlib import Path

    from app.modules.academy.statuses.seed import SEED_STATUSES

    path = Path(__file__).parents[1] / "migrations" / "versions" / "0023_academy_categories_statuses.py"
    spec = importlib.util.spec_from_file_location("migration_0023", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert tuple(tuple(row) for row in module.STATUSES) == tuple(tuple(row[:7]) for row in SEED_STATUSES)


def _config_at_0023(tmp_path, monkeypatch):
    from alembic import command

    url, config = _config_at_0022(tmp_path, monkeypatch)
    command.upgrade(config, "0023")
    return url, config


def test_upgrading_to_head_adds_review_tables_and_dates_and_drops_locked(tmp_path, monkeypatch):
    from alembic import command
    from sqlalchemy import create_engine, inspect

    from app.modules.academy.statuses.seed import SEED_TRANSITIONS

    url, config = _config_at_0023(tmp_path, monkeypatch)
    before = _course_rows(url, "SELECT key, id FROM academy_course_status ORDER BY key")
    command.upgrade(config, "0024")
    ids = {r[0]: r[1] for r in before}
    engine = create_engine(url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        columns = {c["name"] for c in inspector.get_columns("academy_course")}
        reviewer_uniques = inspector.get_unique_constraints("academy_course_reviewer")
    finally:
        engine.dispose()
    assert {"academy_status_transition", "academy_review_event", "academy_course_reviewer"} <= tables
    assert "locked" not in columns and {"starts_on", "ends_on"} <= columns
    assert [tuple(r[:2]) for r in _course_rows(url, "SELECT starts_on, ends_on FROM academy_course")] == [(None, None)] * 3
    assert [set(u["column_names"]) for u in reviewer_uniques] == [{"course_id", "reviewer_id"}]
    rows = _course_rows(url, "SELECT action, label, from_status_id, to_status_id, role, needs_feedback, sort"
                             " FROM academy_status_transition ORDER BY sort")
    assert [tuple(r) for r in rows] == [
        (action, label, ids[source], ids[target], role, int(feedback), sort)
        for action, label, source, target, role, feedback, sort in SEED_TRANSITIONS]
    assert len(rows) == 15
    assert _course_rows(url, "SELECT key, id FROM academy_course_status ORDER BY key") == before


def test_downgrading_to_0023_restores_locked_for_unpublished_courses(tmp_path, monkeypatch):
    from alembic import command

    url, config = _config_at_0023(tmp_path, monkeypatch)
    command.upgrade(config, "0024")
    command.downgrade(config, "0023")
    rows = {r[0]: r[1] for r in _course_rows(url, "SELECT id, locked FROM academy_course")}
    assert rows == {"c1": 0, "c2": 0, "c3": 1}
    assert not _course_rows(url, "SELECT name FROM sqlite_master WHERE name LIKE 'academy_%review%'"
                                 " OR name = 'academy_status_transition'")
    assert "starts_on" not in {r[1] for r in _course_rows(url, "PRAGMA table_info(academy_course)")}


def test_migration_transition_seed_matches_the_app_seed():
    import importlib.util
    from pathlib import Path

    from app.modules.academy.statuses.seed import SEED_TRANSITIONS

    path = Path(__file__).parents[1] / "migrations" / "versions" / "0024_academy_review.py"
    spec = importlib.util.spec_from_file_location("migration_0024", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert tuple(tuple(row) for row in module.TRANSITIONS) == tuple(tuple(row) for row in SEED_TRANSITIONS)


def _config_at_0024(tmp_path, monkeypatch):
    from alembic import command

    url, config = _config_at_0023(tmp_path, monkeypatch)
    command.upgrade(config, "0024")
    return url, config


def test_upgrading_to_0025_flags_the_statuses_that_wait_for_review(tmp_path, monkeypatch):
    from alembic import command

    from app.modules.academy.statuses.seed import SEED_STATUSES

    url, config = _config_at_0024(tmp_path, monkeypatch)
    submitted = _course_rows(url, "SELECT id FROM academy_course_status WHERE key = 'submitted'")[0][0]
    from sqlalchemy import create_engine, text

    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(text(f"UPDATE academy_course SET status_id = '{submitted}' WHERE id = 'c1'"))
    finally:
        engine.dispose()
    command.upgrade(config, "0025")
    flags = {r[0]: r[1] for r in _course_rows(url, "SELECT key, awaiting_review FROM academy_course_status")}
    assert flags == {row[0]: int(row[7]) for row in SEED_STATUSES}
    assert {key for key, flag in flags.items() if flag} == {"submitted", "in_review"}
    assert _course_rows(url, "SELECT status_id FROM academy_course WHERE id = 'c1'")[0][0] == submitted


def test_downgrading_to_0024_drops_the_awaiting_review_flag(tmp_path, monkeypatch):
    from alembic import command

    url, config = _config_at_0024(tmp_path, monkeypatch)
    command.upgrade(config, "0025")
    command.downgrade(config, "0024")
    assert "awaiting_review" not in {r[1] for r in _course_rows(url, "PRAGMA table_info(academy_course_status)")}
    assert len(_course_rows(url, "SELECT id FROM academy_course_status")) == 7
    command.upgrade(config, "0025")


def _config_at_0025(tmp_path, monkeypatch):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    url = f"sqlite:///{tmp_path}/domains.db"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0025")
    return url, config


def _run(url, *statements):
    from sqlalchemy import create_engine, text

    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            for statement in statements:
                connection.execute(text(statement))
    finally:
        engine.dispose()


def _tables(url):
    from sqlalchemy import create_engine, inspect

    engine = create_engine(url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_upgrading_to_0026_drops_the_domain_tables_and_keeps_flags_and_results(tmp_path, monkeypatch):
    from alembic import command

    url, config = _config_at_0025(tmp_path, monkeypatch)
    now = "'2026-01-01 00:00:00'"
    _run(url,
         f"INSERT INTO staff_domain (id, name, description, created_at, updated_at) VALUES ('s1', 'Backend', '', {now}, {now})",
         "INSERT INTO staff_domain_test (id, domain_id, requirement_id) VALUES ('l1', 's1', 'r1'), ('l2', 's1', 'r2')",
         f"INSERT INTO staff_document_visible (id, document_id, created_at) VALUES ('v1', 'd1', {now})",
         "INSERT INTO interview_attempt (id, participant_id, requirement_id, requirement_title, number, minutes,"
         " pass_rating, deadline, status, marks, total, rating_tenths, retake_allowed, created_at, updated_at)"
         f" VALUES ('t1', 'p1', 'r1', 'Role', 1, 20, 6, {now}, 'submitted', 2, 3, 67, 0, {now}, {now})")
    command.upgrade(config, "0026")
    tables = _tables(url)
    assert not {"staff_domain", "staff_domain_test"} & tables and "staff_document_visible" in tables
    assert _course_rows(url, "SELECT document_id FROM staff_document_visible") == [("d1",)]
    assert _course_rows(url, "SELECT id, rating_tenths FROM interview_attempt") == [("t1", 67)]


def test_downgrading_to_0025_recreates_the_domain_tables_empty_with_their_unique_pair(tmp_path, monkeypatch):
    from alembic import command
    from sqlalchemy import create_engine, inspect

    url, config = _config_at_0025(tmp_path, monkeypatch)
    command.upgrade(config, "0026")
    command.downgrade(config, "0025")
    assert {"staff_domain", "staff_domain_test"} <= _tables(url)
    assert _course_rows(url, "SELECT id FROM staff_domain") == [] and _course_rows(url, "SELECT id FROM staff_domain_test") == []
    engine = create_engine(url)
    try:
        unique = {u["name"]: u["column_names"] for u in inspect(engine).get_unique_constraints("staff_domain_test")}
        indexes = {i["name"] for i in inspect(engine).get_indexes("staff_domain_test")}
    finally:
        engine.dispose()
    assert unique == {"uq_staff_domain_test_pair": ["domain_id", "requirement_id"]}
    assert indexes == {"ix_staff_domain_test_domain_id", "ix_staff_domain_test_requirement_id"}
    command.upgrade(config, "0026")
