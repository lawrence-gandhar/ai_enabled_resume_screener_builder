"""The module's services, kept together on the application state."""

from dataclasses import dataclass

from app.module import ExamGateway
from app.modules.academy.admin.service import AdminService
from app.modules.academy.courses.service import CourseService
from app.modules.academy.learning.service import EnrolmentService
from app.modules.academy.ratings.service import RatingService
from app.modules.academy.resources.service import ResourceService


@dataclass(frozen=True)
class Services:
    exams: ExamGateway
    resources: ResourceService
    courses: CourseService
    learning: EnrolmentService
    ratings: RatingService
    admin: AdminService
