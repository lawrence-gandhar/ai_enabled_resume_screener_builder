"""The module's data access: the shared repository plus the Academy's own queries."""

from service_kit.repository import Repository as SharedRepository

from app.modules.academy.models import Resource


class Repository(SharedRepository):
    async def shared_by_others(self, owner_id: str) -> list[Resource]:
        """Resources somebody else marked Shared, newest first."""
        return await self.find(Resource, Resource.shared.is_(True), Resource.owner_id != owner_id,
                               order=Resource.created_at.desc())
