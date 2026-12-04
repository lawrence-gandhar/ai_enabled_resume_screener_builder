"""Academy: courses and resources made by staff, for staff to learn from."""

from pathlib import Path

from litestar import Request
from service_kit.app import Resources

from app.module import DashboardSection, Module
from app.modules.academy.web.staff import MENU, PAGES


async def _dashboard(request: Request) -> DashboardSection:
    return DashboardSection("Academy", [])  # nothing to count yet; the dashboard leaves out empty sections


def build(settings: object, resources: Resources) -> Module:
    return Module(
        name="Academy",
        navigation=(),
        staff_navigation=MENU,
        staff_menu_icon="la-graduation-cap",
        audit_actions={},
        handlers=[*PAGES],
        state={},
        dashboard=_dashboard,
        templates=Path(__file__).parent / "templates",
    )
