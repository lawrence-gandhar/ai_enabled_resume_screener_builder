"""Academy: courses and resources made by staff, for staff to learn from."""

from pathlib import Path

from ai_kit.files import FileStore
from ai_kit.jobs import JobQueue
from ai_kit.llm.base import LanguageModel
from ai_kit.llm.gateway import gateway_client
from ai_kit.llm.live import LiveGatewayClient
from litestar import Request
from service_kit.app import Resources

from app.module import DashboardSection, ExamGateway, LearningReport, LiveSettings, Module
from app.modules.academy.admin.analytics import AnalyticsService
from app.modules.academy.admin.service import AdminService
from app.modules.academy.categories.admin import CategoryAdminService
from app.modules.academy.categories.service import CategoryService
from app.modules.academy.courses.pdf_import.clean import Cleaner
from app.modules.academy.courses.pdf_import.service import KIND as IMPORT_JOB, ImportService
from app.modules.academy.courses.service import CourseService
from app.modules.academy.courses.versions import VersionService
from app.modules.academy.learning.service import EnrolmentService
from app.modules.academy.ratings.service import RatingService
from app.modules.academy.repository import Repository
from app.modules.academy.resources.service import ResourceService
from app.modules.academy.reviews.service import ReviewService
from app.modules.academy.services import Services
from app.modules.academy.statuses.service import StatusService
from app.modules.academy.presenters.admin import BASE, PATH as ADMIN_PATH, tiles
from app.modules.academy.web.admin import PAGES as ADMIN_PAGES
from app.modules.academy.web.analytics import PAGES as ANALYTICS_PAGES
from app.modules.academy.web.categories import PAGES as CATEGORY_PAGES
from app.modules.academy.web.courses import PAGES as COURSE_PAGES
from app.modules.academy.web.learning import PAGES as LEARNING_PAGES
from app.modules.academy.web.ratings import PAGES as RATING_PAGES
from app.modules.academy.web.resources import PAGES as RESOURCE_PAGES
from app.modules.academy.web.reviews import PAGES as REVIEW_PAGES
from app.modules.academy.web.staff import MENU


async def _dashboard(request: Request) -> DashboardSection:
    return DashboardSection("Academy", tiles(await request.app.state.academy.admin.overview()))


def report(module: Module) -> LearningReport:
    """What the Academy tells Staff Learning about a person's courses, for the installer to hand over."""
    return module.state["academy"].admin


def build(settings: object, resources: Resources, *, exams: ExamGateway, queue: JobQueue,
          model: LanguageModel | None = None, live: LiveSettings | None = None) -> Module:
    repository = Repository(resources.sessions)
    found = ResourceService(repository, FileStore(settings.academy_files_path), resources.audit)
    statuses = StatusService(repository)
    categories = CategoryService(repository)
    images = FileStore(settings.academy_files_path / "images", suffix="")
    courses = CourseService(repository, found, statuses, categories, resources.audit, images)
    limits = live.view(settings) if live else settings  # limits and prompt sizes read live
    client = model or (LiveGatewayClient(lambda: live.current().gateway) if live else gateway_client(settings))
    imports = ImportService(repository, courses, FileStore(settings.academy_files_path / "imports"), queue,
                            Cleaner(client, lambda: limits.llm_context_size), resources.audit,
                            lambda: limits.max_upload_mb, lambda: limits.academy_import_max_pages)
    learning = EnrolmentService(repository, resources.audit)
    ratings = RatingService(repository, resources.audit)
    reviews = ReviewService(repository, statuses, resources.audit, exams)
    return Module(
        name="Academy",
        navigation=(("Analytics", f"{BASE}/analytics", "la-chart-bar"),
                    ("Categories", f"{BASE}/categories", "la-sitemap"),
                    ("Courses", ADMIN_PATH, "la-tasks"),
                    ("Resources", "/academy/resources", "la-folder-open")),
        menu_name="Academy",
        menu_icon="la-graduation-cap",
        staff_navigation=MENU,
        staff_menu_icon="la-graduation-cap",
        audit_actions={"resource.add": "Added resource", "resource.update": "Changed resource",
                       "resource.delete": "Deleted resource",
                       "course.create": "Created course", "course.update": "Changed course",
                       "course.delete": "Deleted course", "course.import": "Imported PDF into course", "lesson.change": "Changed lessons",
                       "enrolment.enrol": "Enrolled in course", "enrolment.start": "Started course",
                       "enrolment.pause": "Paused course", "enrolment.resume": "Resumed course",
                       "enrolment.unenrol": "Left course", "rating.save": "Saved rating",
                       "course.submit": "Submitted course for review", "course.withdraw": "Withdrew course",
                       "course.start_review": "Started course review", "course.approve": "Approved course",
                       "course.request_changes": "Requested course changes", "course.hold": "Put course on hold",
                       "course.resume_review": "Resumed course review", "course.unpublish": "Unpublished course",
                       "course.republish": "Republished course", "course.dates": "Changed course dates",
                       "course.reviewers": "Changed course reviewers",
                       "course.publish": "Published course", "course.discard": "Discarded course changes",
                       "category.create": "Added course category", "category.rename": "Renamed course category",
                       "category.move": "Moved course category", "category.activate": "Activated course category",
                       "category.deactivate": "Deactivated course category"},
        handlers=[*ADMIN_PAGES, *ANALYTICS_PAGES, *CATEGORY_PAGES, *RATING_PAGES, *LEARNING_PAGES, *RESOURCE_PAGES, *COURSE_PAGES, *REVIEW_PAGES],
        state={"academy": Services(exams, found, courses, learning, ratings,
                                         AdminService(repository, resources.audit, exams, statuses, categories, images), statuses, categories, reviews,
                                         CategoryAdminService(repository, resources.audit),
                                         AnalyticsService(repository, statuses, categories),
                                         VersionService(repository, statuses, resources.audit), imports)},
        jobs={IMPORT_JOB: imports.run},
        dashboard=_dashboard,
        templates=Path(__file__).parent / "templates",
    )
