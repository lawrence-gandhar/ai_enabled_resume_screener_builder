"""Resume Builder: upload, match and tailor resumes. The application uses only `build`."""

from pathlib import Path

from litestar import Request
from service_kit.app import Resources
from ui_kit import Badge, Tile

from app.module import DashboardSection, Module
from app.modules.resume_builder.container import build_services, ollama_client
from app.modules.resume_builder.controllers import (CVController, MatchController, RequirementController,
                                                    ResumeController)
from app.modules.resume_builder.errors import message
from app.modules.resume_builder.jobs import JobQueue
from app.modules.resume_builder.llm.base import Embedder, LanguageModel, ModelError, ModelStatus
from app.modules.resume_builder.resumes.vectors import VectorStore
from app.modules.resume_builder.settings import ResumeBuilderSettings


async def _model_row(status: ModelStatus) -> dict:
    try:
        await status.check()
    except ModelError as error:
        return {"name": "Ollama", "status": Badge("Unavailable", "danger"), "detail": message(error.code)}
    return {"name": "Ollama", "status": Badge("Available", "success"), "detail": ""}


async def _dashboard(request: Request) -> DashboardSection:
    state = request.app.state
    resumes = await state.resume_builder.resumes.list()
    failed = sum(r.status == "failed" for r in resumes)
    tiles = [
        Tile("Resumes", str(len(resumes)), "la-file-alt"),
        Tile("Ready to match", str(sum(r.status == "ready" for r in resumes)), "la-check-circle", "success"),
        Tile("Failed", str(failed), "la-exclamation-triangle", "danger" if failed else "neutral"),
        Tile("Requirements", str(len(await state.resume_builder.requirements.list())), "la-clipboard-list"),
    ]
    return DashboardSection("Resume Builder", tiles, services=[await _model_row(state.model_status)])


def build(
    settings: ResumeBuilderSettings,
    resources: Resources,
    *,
    queue: JobQueue,
    embedder: Embedder | None = None,
    model: LanguageModel | None = None,
    vectors: VectorStore | None = None,
    model_status: ModelStatus | None = None,
) -> Module:
    services = build_services(settings, resources.sessions, resources.audit, queue=queue, embedder=embedder,
                              model=model, vectors=vectors)
    return Module(
        name="Resume Builder",
        navigation=(("Resumes", "/resumes", "la-file-alt"), ("Requirements", "/requirements", "la-clipboard-list")),
        audit_actions={
            "resume.upload": "Uploaded resume", "resume.retry": "Retried resume", "resume.update": "Corrected candidate",
            "resume.delete": "Deleted resume", "requirement.create": "Added requirement",
            "requirement.update": "Changed requirement", "requirement.delete": "Deleted requirement",
            "match.start": "Started matching", "match.view": "Viewed matches", "cv.generate": "Requested CV",
            "cv.view": "Viewed CV", "cv.download": "Downloaded CV",
        },
        handlers=[ResumeController, RequirementController, MatchController, CVController],
        state={"resume_builder": services, "model_status": model_status or ollama_client(settings)},
        dashboard=_dashboard,
        templates=Path(__file__).parent / "templates",
    )
