"""The module's data access: the shared repository plus changes that span its tables."""

from service_kit.repository import Repository as SharedRepository
from sqlalchemy import delete

from app.modules.staff_learning.models import StaffDocumentVisible


class Repository(SharedRepository):
    async def replace_visible(self, document_ids: list[str]) -> None:
        """The documents staff may download, replaced together."""
        async with self._sessions.begin() as session:
            await session.execute(delete(StaffDocumentVisible))
            session.add_all(StaffDocumentVisible(document_id=i) for i in document_ids)
