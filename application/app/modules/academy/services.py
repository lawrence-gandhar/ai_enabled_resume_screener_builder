"""The module's services, kept together on the application state."""

from dataclasses import dataclass

from app.module import ExamGateway
from app.modules.academy.resources.service import ResourceService


@dataclass(frozen=True)
class Services:
    exams: ExamGateway
    resources: ResourceService
