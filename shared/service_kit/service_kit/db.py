from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, declared_attr


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={"pk": "pk_%(table_name)s", "uq": "uq_%(table_name)s_%(column_0_name)s", "ix": "ix_%(table_name)s_%(column_0_name)s"}
    )

    @declared_attr.directive
    def __mapper_args__(cls) -> dict:
        """A table with a `uuid` column is identified by it in the app (`session.get(Model, uuid)`), though its
        primary key in the database is the integer `id`."""
        table = getattr(cls, "__table__", None)
        return {"primary_key": [table.c.uuid]} if table is not None and "uuid" in table.c else {}


def create_engine_and_sessions(url: str) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(url, pool_pre_ping=True)
    return engine, async_sessionmaker(engine, expire_on_commit=False)
