"""Adding, changing, sharing, deleting and downloading resources."""

from collections.abc import Callable
from datetime import date
from urllib.parse import urlsplit

from ai_kit.errors import Rejected
from ai_kit.files import FileStore, check_pdf, clean_filename
from service_kit.audit.service import AuditService
from service_kit.columns import new_id

from app.modules.academy.clock import utc_today
from app.modules.academy.models import Resource
from app.modules.academy.repository import Repository


def _title(title: str) -> str:
    title = title.strip()
    if not title:
        raise Rejected("bad_title")
    return title


def _link(url: str) -> str:
    url = url.strip()
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        raise Rejected("bad_link") from None
    if parts.scheme not in ("http", "https") or not host:
        raise Rejected("bad_link")
    return url


class ResourceService:
    def __init__(self, repository: Repository, files: FileStore, audit: AuditService,
                 today: Callable[[], date] = utc_today) -> None:
        self._repository, self._files, self._audit, self._today = repository, files, audit, today

    async def mine(self, owner_id: str) -> list[Resource]:
        return await self._repository.find(Resource, Resource.owner_id == owner_id,
                                           order=Resource.created_at.desc())

    async def shared_by_others(self, owner_id: str) -> list[Resource]:
        return await self._repository.shared_by_others(owner_id)

    async def visible(self, owner_id: str, resource_id: str) -> Resource | None:
        """The resource if the person owns it, it is shared, an available catalog course uses it,
        or a course the person is enrolled in or reviews does; checked on every call."""
        resource = await self._repository.get(Resource, resource_id)
        if resource is None:
            return None
        if resource.owner_id == owner_id or resource.shared:
            return resource
        if await self._repository.resource_in_catalog_course(resource_id, self._today()):
            return resource
        if await self._repository.resource_in_enrolled_course(owner_id, resource_id):
            return resource
        return resource if await self._repository.resource_in_reviewed_course(owner_id, resource_id) else None

    async def add_file(self, owner_id: str, who: str, title: str, description: str, filename: str, data: bytes,
                       max_mb: int) -> Resource:
        title = _title(title)
        check_pdf(data, max_mb)
        resource = Resource(id=new_id(), owner_id=owner_id, kind="file", title=title,
                            description=description.strip(), filename=clean_filename(filename), size=len(data))
        self._files.save(resource.id, data)
        try:
            await self._repository.add(resource)
        except BaseException:
            self._files.delete(resource.id)
            raise
        await self._log(who, "add", resource)
        return await self._repository.get(Resource, resource.id)

    async def add_link(self, owner_id: str, who: str, title: str, description: str, url: str) -> Resource:
        title, url = _title(title), _link(url)
        resource = Resource(id=new_id(), owner_id=owner_id, kind="link", title=title,
                            description=description.strip(), url=url)
        await self._repository.add(resource)
        await self._log(who, "add", resource)
        return await self._repository.get(Resource, resource.id)

    async def update(self, owner_id: str, who: str, resource_id: str, title: str, description: str, url: str,
                     shared: bool) -> Resource | None:
        resource = await self._owned(owner_id, resource_id)
        if resource is None:
            return None
        values = {"title": _title(title), "description": description.strip(), "shared": bool(shared)}
        if resource.kind == "link":
            values["url"] = _link(url)
        await self._repository.change(Resource, resource_id, **values)
        await self._log(who, "update", resource)
        return await self._repository.get(Resource, resource_id)

    async def delete(self, owner_id: str, who: str, resource_id: str) -> bool:
        resource = await self._owned(owner_id, resource_id)
        if resource is None:
            return False
        if await self._repository.resource_in_use(resource_id):
            raise Rejected("in_use")
        await self._repository.delete_ratings("resource", resource_id)
        await self._repository.remove(Resource, Resource.id == resource_id)
        self._files.delete(resource_id)
        await self._log(who, "delete", resource)
        return True

    async def download(self, owner_id: str, resource_id: str) -> tuple[str, bytes] | None:
        """A file resource's name and bytes, for its owner, or anyone who may see it."""
        resource = await self.visible(owner_id, resource_id)
        if resource is None or resource.kind != "file":
            return None
        try:
            return resource.filename, self._files.read(resource_id)
        except FileNotFoundError:
            return None

    async def _owned(self, owner_id: str, resource_id: str) -> Resource | None:
        resource = await self._repository.get(Resource, resource_id)
        return resource if resource is not None and resource.owner_id == owner_id else None

    async def _log(self, who: str, action: str, resource: Resource) -> None:
        await self._audit.record(who, f"resource.{action}", resource.title, "success",
                                 {"resource_id": resource.id, "kind": resource.kind})
