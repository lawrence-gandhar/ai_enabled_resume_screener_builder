"""Column definitions shared by the modules' tables."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column


def now() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid4().hex


def primary_id() -> Mapped[str]:
    """The row's UUID, in the column `uuid`: unique, not the primary key. Foreign keys and the app refer to it.

    The mapper still treats it as the row's identity (see `Base`), so `get(Model, uuid)` keeps working."""
    return mapped_column("uuid", Text, unique=True, default=new_id)


def serial_id() -> Mapped[int]:
    """The table's primary key: an integer `id`, numbered by the database. Used only to order and count rows."""
    return mapped_column("id", Integer, primary_key=True, autoincrement=True)


def owner(table: str) -> Mapped[str]:
    return mapped_column(Text, ForeignKey(f"{table}.uuid", ondelete="CASCADE"), index=True)


def created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=now)


def updated() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=now, onupdate=now)
