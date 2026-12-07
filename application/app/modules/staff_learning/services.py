"""The module's services, kept together on the application state."""

from dataclasses import dataclass

from app.module import ExamGateway, LearningReport, RequirementDirectory
from app.modules.staff_learning.materials.service import MaterialService
from app.modules.staff_learning.progress.service import ProgressService


@dataclass(frozen=True)
class Services:
    exams: ExamGateway
    requirements: RequirementDirectory
    progress: ProgressService
    materials: MaterialService
    learning: LearningReport
