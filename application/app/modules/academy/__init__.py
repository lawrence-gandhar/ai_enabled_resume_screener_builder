"""Academy: courses and resources made by staff, for staff to learn from."""

from pathlib import Path

from ai_kit.files import FileStore
from litestar import Request
from service_kit.app import Resources

from app.module import DashboardSection, ExamGateway, Module
from app.modules.academy.repository import Repository
from app.modules.academy.resources.service import ResourceService
from app.modules.academy.services import Services
from app.modules.academy.web.resources import PAGES as RESOURCE_PAGES
from app.modules.academy.web.staff import MENU, PAGES


async def _dashboard(request: Request) -> DashboardSection:
    return DashboardSection("Academy", [])  # nothing to count yet; the dashboard leaves out empty sections


def build(settings: object, resources: Resources, *, exams: ExamGateway) -> Module:
    service = ResourceService(Repository(resources.sessions), FileStore(settings.academy_files_path), resources.audit)
    return Module(
        name="Academy",
        navigation=(),
        staff_navigation=MENU,
        staff_menu_icon="la-graduation-cap",
        audit_actions={"resource.add": "Added resource", "resource.update": "Changed resource",
                       "resource.delete": "Deleted resource"},
        handlers=[*PAGES, *RESOURCE_PAGES],
        state={"academy": Services(exams, service)},
        dashboard=_dashboard,
        templates=Path(__file__).parent / "templates",
    )
