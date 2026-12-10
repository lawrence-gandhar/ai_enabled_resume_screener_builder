"""Tables of the module: the draft being edited and the numbered snapshots of saved settings."""

from datetime import datetime

from service_kit.columns import created, primary_id, serial_id, updated
from service_kit.db import Base
from sqlalchemy import JSON, Boolean, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column


class SettingDraft(Base):
    """One field of the draft. The id is the field name; a key holds a sealed token, not its value."""

    __tablename__ = "setting_draft"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    sealed_token: Mapped[str] = mapped_column(Text, default="")
    key_id: Mapped[str] = mapped_column(Text, default="")
    from_env: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = updated()
    updated_by: Mapped[str] = mapped_column(Text, default="")


class SettingSnapshot(Base):
    """All saved fields at one revision: name to {"value"} or, for a key, {"token", "key_id"}."""

    __tablename__ = "setting_snapshot"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    revision: Mapped[int] = mapped_column(Integer, unique=True)
    values: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = created()
    created_by: Mapped[str] = mapped_column(Text, default="")
