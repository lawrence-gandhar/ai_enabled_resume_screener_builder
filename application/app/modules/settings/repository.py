"""The module's data access."""

from service_kit.repository import Repository
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.modules.settings.models import SettingDraft, SettingSnapshot


class SettingsRepository(Repository):
    async def drafts(self) -> dict[str, SettingDraft]:
        return {row.id: row for row in await self.find(SettingDraft)}

    async def put_drafts(self, rows: list[SettingDraft]) -> None:
        """Insert or replace each draft by its field name."""
        async with self._sessions.begin() as session:
            for row in rows:
                await session.merge(row)

    async def seed_drafts(self, rows: list[SettingDraft]) -> None:
        """Insert drafts that do not exist yet. Another tab seeding at the same moment is not an error."""
        try:
            async with self._sessions.begin() as session:
                session.add_all(rows)
        except IntegrityError:
            pass  # the other writer's rows stay; the caller reads them back

    async def latest_revision(self) -> int:
        async with self._sessions() as session:
            return await session.scalar(select(func.coalesce(func.max(SettingSnapshot.revision), 0)))

    async def latest_snapshot(self) -> SettingSnapshot | None:
        async with self._sessions() as session:
            return await session.scalar(select(SettingSnapshot).order_by(SettingSnapshot.revision.desc()).limit(1))

    async def add_snapshot(self, values: dict, actor: str) -> int:
        """Store the values as the next revision; the number is chosen in the same transaction."""
        async with self._sessions.begin() as session:
            revision = await session.scalar(select(func.coalesce(func.max(SettingSnapshot.revision), 0))) + 1
            session.add(SettingSnapshot(revision=revision, values=values, created_by=actor))
        return revision
