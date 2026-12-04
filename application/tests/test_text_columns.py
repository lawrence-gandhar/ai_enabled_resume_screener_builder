"""Database text columns have no length limit."""

from service_kit.db import Base
from sqlalchemy import String, Text, inspect

from app.modules.academy import models as academy_models  # noqa: F401
from app.modules.data_management.connections import models as connection_models  # noqa: F401
from app.modules.interview_management import models as interview_models  # noqa: F401
from app.modules.resume_builder import models as resume_models  # noqa: F401
from app.modules.settings import models as settings_models  # noqa: F401
from tests.resume_builder.test_migrations import add_resume, database, migrate  # noqa: F401


def test_no_model_column_has_a_length_limit():
    limited = [f"{table.name}.{column.name}" for table in Base.metadata.tables.values() for column in table.columns
               if isinstance(column.type, String) and not isinstance(column.type, Text)]
    assert limited == []


def test_no_migrated_column_has_a_length_limit_and_data_survives(database):  # noqa: F811
    migrate("0006")
    with database.begin() as connection:
        add_resume(connection, 1, "Asha", "a@x.com")
    migrate("head")
    found = inspect(database)
    limited = [f"{table}.{column['name']}" for table in found.get_table_names() if table != "alembic_version"
               for column in found.get_columns(table) if getattr(column["type"], "length", None)]
    assert limited == []
    with database.connect() as connection:
        assert connection.exec_driver_sql("SELECT candidate_name FROM resume").scalar_one() == "Asha"
    migrate("0006", down=True)
    with database.connect() as connection:
        assert connection.exec_driver_sql("SELECT count(*) FROM resume").scalar_one() == 1


def test_old_attempt_questions_have_no_source(database):  # noqa: F811
    migrate("0015")
    with database.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO interview_attempt_question (id, attempt_id, position, text, options, correct, marks) "
            f"VALUES ('{'1' * 32}', '{'2' * 32}', 0, 'Q?', '[]', 0, 1)")
    migrate("head")
    with database.connect() as connection:
        row = connection.exec_driver_sql(
            "SELECT passage, quote, document_id, document_name FROM interview_attempt_question").one()
    assert tuple(row) == ("", "", None, "")
    migrate("0015", down=True)
    with database.connect() as connection:
        assert connection.exec_driver_sql("SELECT count(*) FROM interview_attempt_question").scalar_one() == 1
