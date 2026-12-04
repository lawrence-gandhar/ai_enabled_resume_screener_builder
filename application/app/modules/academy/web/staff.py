"""The staff pages of the Academy: learning, catalog, created courses and resources."""

from dataclasses import dataclass

from litestar import Controller, Request, get
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import app_page

from app.modules.academy.permissions import Permission

PATH = "/academy"


@dataclass(frozen=True)
class Shelf:
    """What one Academy page says while it has nothing to show."""

    address: str
    title: str
    subtitle: str
    empty: str
    icon: str


MY_LEARNING = Shelf(PATH, "My Learning", "Courses you have enrolled in.", "You have not enrolled in any course yet.",
                    "la-book-reader")
CATALOG = Shelf(f"{PATH}/catalog", "Catalog", "Courses created by other staff.", "No courses are published yet.",
                "la-th-list")
CREATED = Shelf(f"{PATH}/created", "Created Courses", "Courses you have created.",
                "You have not created any course yet.", "la-chalkboard-teacher")
RESOURCES = Shelf(f"{PATH}/resources", "Resources", "Files and links you share for others to read.",
                  "You have not added any resource yet.", "la-folder-open")
MENU = tuple((shelf.title, shelf.address, shelf.icon) for shelf in (MY_LEARNING, CATALOG, CREATED, RESOURCES))


def _page(request: Request, shelf: Shelf, **more) -> Template:
    return app_page(request, "academy_page.html", shelf.address, title=shelf.title, shelf=shelf, **more)


class AcademyController(Controller):
    path = PATH
    guards = [require(Permission.USE_ACADEMY, "academy")]

    @get()
    async def my_learning(self, request: Request) -> Template:
        return _page(request, MY_LEARNING)

    @get("/catalog")
    async def catalog(self, request: Request) -> Template:
        return _page(request, CATALOG)

    @get("/created")
    async def created(self, request: Request) -> Template:
        return _page(request, CREATED)

    @get("/resources")
    async def resources(self, request: Request) -> Template:
        return _page(request, RESOURCES, admin_materials=True)


PAGES = [AcademyController]
