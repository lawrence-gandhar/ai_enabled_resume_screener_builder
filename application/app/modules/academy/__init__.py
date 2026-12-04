"""Academy: courses and resources made by staff, for staff to learn from."""

from pathlib import Path

from ai_kit.files import FileStore
from litestar import Request
from service_kit.app import Resources

from app.module import DashboardSection, ExamGateway, LearningReport, Module
from app.modules.academy.admin.service import AdminService
from app.modules.academy.categories.service import CategoryService
from app.modules.academy.courses.service import CourseService
from app.modules.academy.learning.service import EnrolmentService
from app.modules.academy.ratings.service import RatingService
from app.modules.academy.repository import Repository
from app.modules.academy.resources.service import ResourceService
from app.modules.academy.services import Services
from app.modules.academy.statuses.service import StatusService
from app.modules.academy.presenters.admin import PATH as ADMIN_PATH, tiles
from app.modules.academy.web.admin import PAGES as ADMIN_PAGES
from app.modules.academy.web.courses import PAGES as COURSE_PAGES
from app.modules.academy.web.learning import PAGES as LEARNING_PAGES
from app.modules.academy.web.ratings import PAGES as RATING_PAGES
from app.modules.academy.web.resources import PAGES as RESOURCE_PAGES
from app.modules.academy.web.staff import MENU


async def _dashboard(request: Request) -> DashboardSection:
    return DashboardSection("Academy", tiles(await request.app.state.academy.admin.overview()))


def report(module: Module) -> LearningReport:
    """What the Academy tells Staff Learning about a person's courses, for the installer to hand over."""
    return module.state["academy"].admin


def build(settings: object, resources: Resources, *, exams: ExamGateway) -> Module:
    repository = Repository(resources.sessions)
    found = ResourceService(repository, FileStore(settings.academy_files_path), resources.audit)
    statuses = StatusService(repository)
    categories = CategoryService(repository)
    courses = CourseService(repository, found, statuses, categories, resources.audit)
    learning = EnrolmentService(repository, resources.audit)
    ratings = RatingService(repository, resources.audit)
    return Module(
        name="Academy",
        navigation=(("Courses", ADMIN_PATH, "la-graduation-cap"),),
        staff_navigation=MENU,
        staff_menu_icon="la-graduation-cap",
        audit_actions={"resource.add": "Added resource", "resource.update": "Changed resource",
                       "resource.delete": "Deleted resource",
                       "course.create": "Created course", "course.update": "Changed course",
                       "course.publish": "Published course", "course.unpublish": "Unpublished course",
                       "course.delete": "Deleted course", "lesson.change": "Changed lessons",
                       "enrolment.enrol": "Enrolled in course", "enrolment.start": "Started course",
                       "enrolment.pause": "Paused course", "enrolment.resume": "Resumed course",
                       "enrolment.unenrol": "Left course", "rating.save": "Saved rating",
                       "course.admin_unpublish": "Unpublished course (Admin)",
                       "course.admin_republish": "Republished course (Admin)"},
        handlers=[*ADMIN_PAGES, *RATING_PAGES, *LEARNING_PAGES, *RESOURCE_PAGES, *COURSE_PAGES],
        state={"academy": Services(exams, found, courses, learning, ratings,
                                         AdminService(repository, resources.audit, exams, statuses), statuses, categories)},
        dashboard=_dashboard,
        templates=Path(__file__).parent / "templates",
    )
