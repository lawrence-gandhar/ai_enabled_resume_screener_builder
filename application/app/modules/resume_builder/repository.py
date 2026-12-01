"""Resume Builder's data access: the shared repository plus deletes that span its tables."""

from service_kit.repository import Repository as SharedRepository
from sqlalchemy import delete, update

from app.modules.resume_builder.matching.models import CriterionAnswer, Rating, RatingState
from app.modules.resume_builder.models import Requirement, Resume, ResumeChunk, TailoredCV
from app.modules.resume_builder.people.kinds import KINDS


class Repository(SharedRepository):
    async def delete_resume(self, resume_id: str) -> None:
        async with self._sessions.begin() as session:
            for model in (TailoredCV, ResumeChunk, CriterionAnswer, Rating, RatingState):
                await session.execute(delete(model).where(model.resume_id == resume_id))
            for kind in KINDS.values():
                await session.execute(
                    update(kind.table).where(kind.table.resume_id == resume_id).values(resume_id=None))
            await session.execute(delete(Resume).where(Resume.id == resume_id))

    async def delete_requirement(self, requirement_id: str) -> None:
        async with self._sessions.begin() as session:
            for model in (TailoredCV, Rating, RatingState):
                await session.execute(delete(model).where(model.requirement_id == requirement_id))
            await session.execute(delete(Requirement).where(Requirement.id == requirement_id))
