import re
from collections.abc import Awaitable, Callable

from service_kit.audit.service import AuditService
from service_kit.errors import AppError, ErrorCode

from app.modules.resume_builder.errors import Rejected
from app.modules.resume_builder.models import Requirement
from app.modules.resume_builder.repository import Repository

def parse(data: dict[str, str]) -> dict:
    errors: dict[str, str] = {}
    title, description = str(data.get("title", "")).strip(), str(data.get("description", "")).strip()
    if not title or len(title) > 150:
        errors["title"] = "Enter a title of 150 characters or fewer."
    skills = {}
    for name in ("must_have", "nice_to_have"):
        lines = (line.strip() for line in str(data.get(name, "")).splitlines())
        skills[name] = list(dict.fromkeys(line for line in lines if line))
    if not skills["must_have"]:
        errors["must_have"] = "Enter at least one line."
    years_text = str(data.get("min_years", "")).strip()
    years = int(years_text) if re.fullmatch(r"[0-9]{1,2}", years_text) else None
    if years_text and (years is None or years > 50):
        errors["min_years"] = "Enter a whole number from 0 to 50, or leave it blank."
    pass_text = str(data.get("pass_score", "")).strip() or "7"
    pass_score = int(pass_text) if re.fullmatch(r"[0-9]{1,2}", pass_text) else 0
    if not 1 <= pass_score <= 10:
        errors["pass_score"] = "Enter a whole number from 1 to 10."
    if errors:
        raise Rejected(errors=errors)
    return {"title": title, "description": description, "min_years": years, "pass_score": pass_score, **skills}


class RequirementService:
    def __init__(self, repository: Repository, audit: AuditService,
                 on_change: Callable[[str], Awaitable[None]] | None = None) -> None:
        self._repository, self._audit, self._on_change = repository, audit, on_change

    async def list(self) -> list[Requirement]:
        return await self._repository.find(Requirement, order=Requirement.created_at.desc())

    async def get(self, requirement_id: str) -> Requirement:
        found = await self._repository.get(Requirement, requirement_id)
        if found is None:
            raise AppError(ErrorCode.NOT_FOUND, "That requirement no longer exists", 404)
        return found

    async def create(self, actor: str, data: dict[str, str]) -> Requirement:
        requirement = Requirement(**parse(data))
        await self._repository.add(requirement)
        await self._log(actor, "create", requirement)
        await self._changed(requirement.id)
        return requirement

    async def update(self, actor: str, requirement_id: str, data: dict[str, str]) -> Requirement:
        await self.get(requirement_id)
        await self._repository.change(Requirement, requirement_id, **parse(data))
        requirement = await self.get(requirement_id)
        await self._log(actor, "update", requirement)
        await self._changed(requirement_id)
        return requirement

    async def delete(self, actor: str, requirement_id: str) -> None:
        requirement = await self.get(requirement_id)
        await self._repository.delete_requirement(requirement_id)
        await self._log(actor, "delete", requirement)

    async def _changed(self, requirement_id: str) -> None:
        if self._on_change:
            await self._on_change(requirement_id)

    async def _log(self, actor: str, action: str, requirement: Requirement) -> None:
        await self._audit.record(actor, f"requirement.{action}", requirement.title, "success",
                                 {"requirement_id": requirement.id})
