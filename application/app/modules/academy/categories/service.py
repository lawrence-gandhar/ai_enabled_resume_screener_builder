"""Reading the course categories and deciding which a course may be put in."""

from dataclasses import dataclass

from ai_kit.errors import Rejected

from app.modules.academy.models import Category
from app.modules.academy.repository import Repository


@dataclass(frozen=True)
class CategoryChoice:
    id: str
    label: str


class CategoryService:
    def __init__(self, repository: Repository) -> None:
        self._repository = repository

    async def choices(self) -> list[CategoryChoice]:
        """The categories a new course may take, labelled with their parent."""
        return [CategoryChoice(id, label) for id, label in (await self._selectable()).items()]

    async def labels(self) -> dict[str, str]:
        """Every category's label, parent first, for listing courses in one query."""
        everything = await self._repository.categories()
        by_id = {category.id: category for category in everything}
        return {category.id: f"{by_id[category.parent_id].name} / {category.name}" if category.parent_id in by_id
                else category.name for category in everything}

    async def name_of(self, category_id: str) -> str:
        """The category's name for display; empty for none or an unknown ID."""
        category = await self._repository.get(Category, category_id) if category_id else None
        return category.name if category is not None else ""

    async def check(self, category_id: str, current: str = "") -> None:
        """Refuse a category that is not selectable, unless the course already has it."""
        if not (category_id and category_id == current) and category_id not in await self._selectable():
            raise Rejected("bad_category")

    async def _selectable(self) -> dict[str, str]:
        """Selectable category IDs with their labels, in display order."""
        everything = await self._repository.categories()
        by_id = {category.id: category for category in everything}
        parents = {category.parent_id for category in everything if category.parent_id}
        found = {}
        for category in everything:
            parent = by_id.get(category.parent_id)
            if not category.active or category.id in parents or (category.parent_id and (parent is None or not parent.active)):
                continue
            found[category.id] = f"{parent.name} / {category.name}" if parent is not None else category.name
        return found
