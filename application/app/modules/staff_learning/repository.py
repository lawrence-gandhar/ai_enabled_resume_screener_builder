"""The module's data access: the shared repository plus changes that span its tables."""

from service_kit.repository import Repository as SharedRepository
from sqlalchemy import delete

from app.modules.staff_learning.models import StaffDocumentVisible, StaffDomain, StaffDomainTest


class Repository(SharedRepository):
    async def delete_domain(self, domain_id: str) -> None:
        """Only the subject and its grouping; the tests themselves belong to another module."""
        async with self._sessions.begin() as session:
            await session.execute(delete(StaffDomainTest).where(StaffDomainTest.domain_id == domain_id))
            await session.execute(delete(StaffDomain).where(StaffDomain.id == domain_id))

    async def replace_tests(self, domain_id: str, requirement_ids: list[str]) -> None:
        """A subject's tests, replaced together."""
        async with self._sessions.begin() as session:
            await session.execute(delete(StaffDomainTest).where(StaffDomainTest.domain_id == domain_id))
            session.add_all(StaffDomainTest(domain_id=domain_id, requirement_id=r) for r in requirement_ids)

    async def replace_visible(self, document_ids: list[str]) -> None:
        """The documents staff may download, replaced together."""
        async with self._sessions.begin() as session:
            await session.execute(delete(StaffDocumentVisible))
            session.add_all(StaffDocumentVisible(document_id=i) for i in document_ids)
