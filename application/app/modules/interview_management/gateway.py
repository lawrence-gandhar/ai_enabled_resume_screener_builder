"""The exam flow as other modules may use it: views of attempts for one participant, never the models."""

from __future__ import annotations

from collections.abc import Iterable

from ai_kit.files import FileStore
from service_kit.auth.service import Authenticator
from service_kit.errors import AppError, ErrorCode
from service_kit.permissions import Actor

from app.module import AttemptView, QuestionView, ReviewItem, RunningTest, StudyDocument
from app.modules.interview_management.container import Services
from app.modules.interview_management.exams.attempts import utc
from app.modules.interview_management.exams.marking import passed
from app.modules.interview_management.models import Attempt, Document, Participant
from app.modules.interview_management.participants.authenticator import ParticipantAuthenticator

STAFF = "staff"


class StaffAuthenticator:
    """Sign-in for enabled staff; a candidate, a disabled account or a converted one is refused every time."""

    def __init__(self, inner: ParticipantAuthenticator) -> None:
        self._inner = inner

    async def verify(self, username: str, password: str) -> Actor | None:
        actor = await self._inner.verify(username, password)
        if actor is None:
            return None
        row = await self._inner._by_username(username)
        return actor if row and row.kind == STAFF and row.enabled else None

    async def actor_for(self, session_id: str | None) -> Actor | None:
        row = await self._row(session_id)
        return Actor(row.username, session_id=row.session_stamp, label=row.name) if row else None

    async def known_name(self, username: str) -> str:
        return await self._inner.known_name(username)

    async def _row(self, session_id: str | None) -> Participant | None:
        row = await self._inner.account(session_id)
        return row if row and row.kind == STAFF and row.enabled else None


class InterviewGateway:
    def __init__(self, services: Services, files: FileStore) -> None:
        self._s, self._files = services, files
        self._authenticator = StaffAuthenticator(ParticipantAuthenticator(services.repository))

    def staff_authenticator(self) -> Authenticator:
        return self._authenticator

    async def participant_id(self, session_id: str | None) -> str | None:
        row = await self._authenticator._row(session_id)
        return row.id if row else None

    async def running_tests(self) -> list[RunningTest]:
        found = []
        for requirement in await self._s.links.requirements():
            if setup := await self._s.setups.available(requirement.id):
                found.append(RunningTest(requirement.id, requirement.title, setup.question_count, setup.minutes,
                                         setup.pass_rating))
        return found

    async def assigned(self, participant_id: str) -> set[str]:
        return {requirement.id for _, requirement in await self._s.assignments.for_participant(participant_id)}

    async def start(self, participant_id: str, requirement_id: str) -> AttemptView:
        participant = await self._s.repository.get(Participant, participant_id)
        if participant is None:
            raise AppError(ErrorCode.NOT_FOUND, "That participant does not exist", 404)
        return self._view(await self._s.attempts.start(participant, requirement_id, unlimited=True))

    async def questions(self, participant_id: str, attempt_id: str) -> list[QuestionView] | None:
        if await self._own(participant_id, attempt_id) is None:
            return None
        return [QuestionView(row.id, row.position, row.text, list(row.options), row.marks, row.chosen)
                for row in await self._s.attempts.questions(attempt_id)]

    async def save_answer(self, participant_id: str, attempt_id: str, question_id: str, option: int) -> bool:
        return await self._s.attempts.answer(participant_id, attempt_id, question_id, option)

    async def submit(self, participant_id: str, attempt_id: str, choices: dict[str, int],
                     violation: str = "") -> AttemptView | None:
        if await self._own(participant_id, attempt_id) is None:
            return None
        return self._view(await self._s.attempts.submit(participant_id, attempt_id, choices, violation))

    async def attempts(self, participant_id: str) -> list[AttemptView]:
        mine = await self._s.repository.find(Attempt, Attempt.participant_id == participant_id,
                                             order=Attempt.created_at.desc())
        settled = [await self._s.attempts.settle(a) for a in mine]  # only this person's, never anyone else's
        return [self._view(a) for a in settled if a.status != "open"]

    async def attempt(self, participant_id: str, attempt_id: str) -> AttemptView | None:
        found = await self._own(participant_id, attempt_id)
        return self._view(found) if found else None

    async def review(self, participant_id: str, attempt_id: str) -> list[ReviewItem] | None:
        found = await self._own(participant_id, attempt_id)
        if found is None or found.status == "open":
            return None
        return [ReviewItem(r.text, list(r.options), r.correct, r.chosen, r.marks, r.passage, r.quote,
                           r.document_name) for r in await self._s.attempts.questions(attempt_id)]

    async def documents(self, requirement_ids: Iterable[str]) -> list[StudyDocument]:
        wanted = set(requirement_ids)
        linked = await self._s.links.by_requirement()
        names = {d.id: d.filename for d in await self._s.repository.find(Document)}
        found = []
        for document_id, name in names.items():
            ids = tuple(sorted(r for r in wanted if document_id in linked.get(r, ())))
            if ids:
                found.append(StudyDocument(document_id, name, ids))
        return sorted(found, key=lambda d: (d.name.casefold(), d.id))

    async def document_file(self, document_id: str) -> tuple[str, bytes] | None:
        document = await self._s.repository.get(Document, document_id)
        if document is None:
            return None
        try:
            return document.filename, self._files.read(document_id)
        except FileNotFoundError:
            return None

    async def staff_members(self) -> list[tuple[str, str]]:
        staff = await self._s.repository.find(
            Participant, Participant.kind == STAFF, Participant.enabled.is_(True))
        return [(p.id, p.name) for p in sorted(staff, key=lambda p: (p.name.casefold(), p.username))]

    async def _own(self, participant_id: str, attempt_id: str) -> Attempt | None:
        """The attempt, settled, only if it is this participant's."""
        found = await self._s.repository.get(Attempt, attempt_id)
        if found is None or found.participant_id != participant_id:
            return None
        return await self._s.attempts.settle(found)

    def _view(self, attempt: Attempt) -> AttemptView:
        return AttemptView(
            attempt.id, attempt.requirement_id, attempt.requirement_title, attempt.number, attempt.status,
            attempt.marks, attempt.total, attempt.rating_tenths, attempt.status != "open" and passed(attempt),
            utc(attempt.created_at), utc(attempt.submitted_at) if attempt.submitted_at else None,
            self._s.attempts.seconds_left(attempt))
