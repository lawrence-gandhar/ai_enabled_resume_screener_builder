"""Resume Builder: build profiles from CVs, match them and tailor CVs. The application uses only `build`."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path

from ai_kit.jobs import JobQueue
from ai_kit.llm.base import Embedder, LanguageModel, ModelError, ModelStatus
from ai_kit.vectors import VectorStore
from litestar import Request
from service_kit.app import Resources
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from ui_kit import Badge, Tile

from app.module import DashboardSection, LiveSettings, Module, RequirementDirectory
from app.modules.resume_builder.container import build_services, model_client
from app.modules.resume_builder.people.directory import PersonDirectory
from app.modules.resume_builder.errors import message
from app.modules.resume_builder.repository import Repository
from app.modules.resume_builder.requirements.directory import Directory
from app.modules.resume_builder.settings import ResumeBuilderSettings
from app.modules.resume_builder.web.batches import BatchController
from app.modules.resume_builder.web.cvs import CVController
from app.modules.resume_builder.web.matches import MatchController
from app.modules.resume_builder.web.people import PeopleController
from app.modules.resume_builder.web.requirements import RequirementController


async def _model_row(status: ModelStatus) -> dict:
    try:
        await status.check()
    except ModelError as error:
        return {"name": "AI gateway", "status": Badge("Unavailable", "danger"), "detail": message(error.code)}
    return {"name": "AI gateway", "status": Badge("Available", "success"), "detail": ""}


async def _dashboard(request: Request) -> DashboardSection:
    state = request.app.state
    resumes = await state.resume_builder.resumes.list()
    failed = sum(r.status == "failed" for r in resumes)
    tiles = [
        Tile("People", str(len(await state.resume_builder.people.list())), "la-users"),
        Tile("CVs", str(len(resumes)), "la-file-alt"),
        Tile("Failed uploads", str(failed), "la-exclamation-triangle", "danger" if failed else "neutral"),
        Tile("Requirements", str(len(await state.resume_builder.requirements.list())), "la-clipboard-list"),
    ]
    return DashboardSection("Resume Builder", tiles, services=[await _model_row(state.model_status)])


def directory(sessions: async_sessionmaker[AsyncSession]) -> RequirementDirectory:
    """The requirements alone, for a service that runs nothing else of this module."""
    return Directory(Repository(sessions))


def build(
    settings: ResumeBuilderSettings,
    resources: Resources,
    *,
    queue: JobQueue,
    embedder: Embedder | None = None,
    model: LanguageModel | None = None,
    vectors: VectorStore | None = None,
    model_status: ModelStatus | None = None,
    live: LiveSettings | None = None,
    saver: Callable[[], AbstractAsyncContextManager] | None = None,
) -> Module:
    services = build_services(settings, resources.sessions, resources.audit, queue=queue, embedder=embedder,
                              model=model, vectors=vectors, live=live, saver=saver)
    return Module(
        name="Resume Builder",
        navigation=(("People", "/people", "la-users"), ("Requirements", "/requirements", "la-clipboard-list")),
        audit_actions={
            "resume.upload": "Uploaded CV", "resume.retry": "Read CV again", "resume.delete": "Deleted CV",
            "resume.analyze": "Analyzed CV", "batch.pause": "Paused batch", "batch.resume": "Resumed batch",
            "batch.retry": "Retried failed CVs in batch",
            "resume.download": "Downloaded original CV", "person.view": "Viewed person",
            "person.delete": "Deleted person", "person.fetch": "Fetched profile from IEMS", "requirement.create": "Added requirement",
            "requirement.update": "Changed requirement", "requirement.delete": "Deleted requirement",
            "match.start": "Started rating", "match.remove": "Removed from matches", "match.view": "Viewed matches", "match.compare": "Compared candidates", "cv.generate": "Requested CV",
            "cv.view": "Viewed CV", "cv.download": "Downloaded CV",
        },
        handlers=[PeopleController, RequirementController, MatchController, CVController, BatchController],
        state={"resume_builder": services, "model_status": model_status or model_client(settings, live)},
        dashboard=_dashboard,
        templates=Path(__file__).parent / "templates",
        jobs=services.jobs,
        requirements=Directory(services.repository),
        people=PersonDirectory(resources.sessions),
    )
