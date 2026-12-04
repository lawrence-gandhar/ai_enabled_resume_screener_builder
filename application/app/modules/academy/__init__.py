"""Academy: courses and resources made by staff, for staff to learn from."""

from pathlib import Path

from ai_kit.files import FileStore
from litestar import Request
from service_kit.app import Resources

from app.module import DashboardSection, ExamGateway, Module
from app.modules.academy.courses.service import CourseService
from app.modules.academy.learning.service import EnrolmentService
from app.modules.academy.ratings.service import RatingService
from app.modules.academy.repository import Repository
from app.modules.academy.resources.service import ResourceService
from app.modules.academy.services import Services
from app.modules.academy.web.courses import PAGES as COURSE_PAGES
from app.modules.academy.web.learning import PAGES as LEARNING_PAGES
from app.modules.academy.web.ratings import PAGES as RATING_PAGES
from app.modules.academy.web.resources import PAGES as RESOURCE_PAGES
from app.modules.academy.web.staff import MENU


async def _dashboard(request: Request) -> DashboardSection:
    return DashboardSection("Academy", [])  # nothing to count yet; the dashboard leaves out empty sections


def build(settings: object, resources: Resources, *, exams: ExamGateway) -> Module:
    repository = Repository(resources.sessions)
    found = ResourceService(repository, FileStore(settings.academy_files_path), resources.audit)
    courses = CourseService(repository, found, resources.audit)
    learning = EnrolmentService(repository, resources.audit)
    ratings = RatingService(repository, resources.audit)
    return Module(
        name="Academy",
        navigation=(),
        staff_navigation=MENU,
        staff_menu_icon="la-graduation-cap",
        audit_actions={"resource.add": "Added resource", "resource.update": "Changed resource",
                       "resource.delete": "Deleted resource",
                       "course.create": "Created course", "course.update": "Changed course",
                       "course.publish": "Published course", "course.unpublish": "Unpublished course",
                       "course.delete": "Deleted course", "lesson.change": "Changed lessons",
                       "enrolment.enrol": "Enrolled in course", "enrolment.start": "Started course",
                       "enrolment.pause": "Paused course", "enrolment.resume": "Resumed course",
                       "enrolment.unenrol": "Left course", "rating.save": "Saved rating"},
        handlers=[*RATING_PAGES, *LEARNING_PAGES, *RESOURCE_PAGES, *COURSE_PAGES],
        state={"academy": Services(exams, found, courses, learning, ratings)},
        dashboard=_dashboard,
        templates=Path(__file__).parent / "templates",
    )
