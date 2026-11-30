import os

from alembic import context
from sqlalchemy import create_engine

from app.audit import models as audit_models  # noqa: F401  registers tables
from app.connections import models as connection_models  # noqa: F401
from app.db import Base

# psycopg 3 serves both the async application and this synchronous run.
url = os.environ["DATABASE_URL"].replace("+aiosqlite", "")
engine = create_engine(url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
