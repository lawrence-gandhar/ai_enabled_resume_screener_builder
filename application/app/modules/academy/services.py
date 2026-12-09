"""The module's services, kept together on the application state."""

from dataclasses import dataclass

from app.module import ExamGateway
from app.modules.academy.admin.analytics import AnalyticsService
from app.modules.academy.admin.service import AdminService
from app.modules.academy.categories.admin import CategoryAdminService
from app.modules.academy.categories.service import CategoryService
from app.modules.academy.courses.pdf_import.service import ImportService
from app.modules.academy.courses.service import CourseService
from app.modules.academy.courses.versions import VersionService
from app.modules.academy.learning.service import EnrolmentService
from app.modules.academy.ratings.service import RatingService
from app.modules.academy.resources.service import ResourceService
from app.modules.academy.reviews.service import ReviewService
from app.modules.academy.statuses.service import StatusService


@dataclass(frozen=True)
class Services:
    exams: ExamGateway
    resources: ResourceService
    courses: CourseService
    learning: EnrolmentService
    ratings: RatingService
    admin: AdminService
    statuses: StatusService
    categories: CategoryService
    reviews: ReviewService
    category_admin: CategoryAdminService
    analytics: AnalyticsService
    versions: VersionService
    imports: ImportService
