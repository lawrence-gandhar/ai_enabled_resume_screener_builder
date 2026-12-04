"""Staff Learning: domains, study materials and staff progress for the staff of the company."""

from datetime import UTC, datetime
from pathlib import Path

from litestar import Request
from service_kit.app import Resources

from app.module import DashboardSection, ExamGateway, LearningReport, Module, RequirementDirectory
from app.modules.staff_learning.domains.service import DomainService
from app.modules.staff_learning.materials.service import MaterialService
from app.modules.staff_learning.presenters.overview import section as overview
from app.modules.staff_learning.progress.service import ProgressService
from app.modules.staff_learning.repository import Repository
from app.modules.staff_learning.services import Services
from app.modules.staff_learning.web.admin import PAGES as ADMIN_PAGES
from app.modules.staff_learning.web.staff import PAGES


async def _dashboard(request: Request) -> DashboardSection:
    learning = request.app.state.learning
    return await overview(learning.progress, learning.exams, datetime.now(UTC))


def build(settings: object, resources: Resources, *, exams: ExamGateway,
          requirements: RequirementDirectory, learning: LearningReport) -> Module:
    repository = Repository(resources.sessions)
    domains = DomainService(repository, requirements, resources.audit)
    return Module(
        name="Staff Learning",
        navigation=(("Domains", "/learning/domains", "la-sitemap"), ("Study materials", "/learning/materials", "la-book"),
                    ("Staff progress", "/learning/staff", "la-user-graduate")),
        staff_navigation=(("Dashboard", "/staff", "la-th-large"), ("Tests", "/staff/tests", "la-clipboard-check"),
                          ("My results", "/staff/results", "la-poll")),
        audit_actions={"domain.create": "Created domain", "domain.update": "Renamed domain",
                       "domain.delete": "Deleted domain", "domain.tests": "Changed domain tests",
                       "material.visibility": "Changed study materials"},
        handlers=[*ADMIN_PAGES, *PAGES],
        state={"learning": Services(exams, domains, ProgressService(exams, domains),
                                    MaterialService(exams, repository, domains, resources.audit),
                                    learning)},
        dashboard=_dashboard,
        templates=Path(__file__).parent / "templates",
    )
