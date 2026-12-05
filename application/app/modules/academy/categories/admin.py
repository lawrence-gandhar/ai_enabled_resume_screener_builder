"""The Admin's rules for the course categories: adding, renaming, ordering and switching them on and off."""

from dataclasses import dataclass

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService

from app.modules.academy.models import Category
from app.modules.academy.repository import Repository

STEP = 10


@dataclass(frozen=True)
class CategoryNode:
    category: Category
    depth: int
    courses: int
    parent_active: bool
    can_move_up: bool
    can_move_down: bool


class CategoryAdminService:
    def __init__(self, repository: Repository, audit: AuditService) -> None:
        self._repository, self._audit = repository, audit

    async def tree(self) -> list[CategoryNode]:
        everything = await self._repository.categories()
        by_id = {category.id: category for category in everything}
        counts = await self._repository.category_course_counts()
        siblings: dict[str, list[str]] = {}
        for category in everything:
            siblings.setdefault(category.parent_id, []).append(category.id)
        nodes = []
        for category in everything:
            group = siblings[category.parent_id]
            index = group.index(category.id)
            parent = by_id.get(category.parent_id)
            nodes.append(CategoryNode(category, 1 if category.parent_id else 0, counts.get(category.id, 0),
                                      parent.active if parent is not None else True,
                                      index > 0, index < len(group) - 1))
        return nodes

    async def add(self, who: str, name: str, parent_id: str = "") -> Category:
        name = await self._checked_name(name, parent_id)
        if parent_id:
            parent = await self._repository.get(Category, parent_id)
            if parent is None or parent.parent_id:
                raise Rejected("bad_parent")
            if parent_id in await self._repository.category_course_counts():
                raise Rejected("parent_has_courses")
        last = max((c.sort for c in await self._siblings(parent_id)), default=0)
        category = Category(parent_id=parent_id, name=name, active=True, sort=last + STEP)
        await self._repository.add(category)
        await self._log(who, "category.create", category)
        return await self._repository.get(Category, category.id)

    async def rename(self, who: str, category_id: str, name: str) -> Category | None:
        category = await self._repository.get(Category, category_id)
        if category is None:
            return None
        name = await self._checked_name(name, category.parent_id, exclude=category_id)
        await self._repository.change(Category, category_id, name=name)
        await self._log(who, "category.rename", category)
        return await self._repository.get(Category, category_id)

    async def move(self, who: str, category_id: str, direction: str) -> bool:
        category = await self._repository.get(Category, category_id)
        if category is None:
            return False
        siblings = await self._siblings(category.parent_id)
        index = next(i for i, item in enumerate(siblings) if item.id == category_id)
        target = index - 1 if direction == "up" else index + 1
        if not 0 <= target < len(siblings):
            return True
        order = [item.id for item in siblings]
        order[index], order[target] = order[target], order[index]
        for position, item_id in enumerate(order, start=1):
            await self._repository.change(Category, item_id, sort=position * STEP)
        await self._log(who, "category.move", category)
        return True

    async def set_active(self, who: str, category_id: str, active: bool) -> Category | None:
        category = await self._repository.get(Category, category_id)
        if category is None:
            return None
        await self._repository.change(Category, category_id, active=active)
        await self._log(who, "category.activate" if active else "category.deactivate", category)
        return await self._repository.get(Category, category_id)

    async def _siblings(self, parent_id: str) -> list[Category]:
        return [c for c in await self._repository.categories() if c.parent_id == parent_id]

    async def _checked_name(self, name: str, parent_id: str, exclude: str = "") -> str:
        name = name.strip()
        if not name:
            raise Rejected("bad_name")
        taken = {c.name.casefold() for c in await self._siblings(parent_id) if c.id != exclude}
        if name.casefold() in taken:
            raise Rejected("duplicate_name")
        return name

    async def _log(self, who: str, action: str, category: Category) -> None:
        await self._audit.record(who, action, category.name, "success", {"category_id": category.id})
