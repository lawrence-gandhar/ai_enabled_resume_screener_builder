"""The learning pages as plain rows for their templates."""

from dataclasses import dataclass

from app.modules.academy.learning.service import LearningRow, Progress
from app.modules.academy.presenters.courses import FORMER, PATH

NOTICES = {"enrolled": "You are enrolled.", "started": "Course started.", "paused": "Course paused.",
           "resumed": "Course resumed.", "left": "You left the course."}
# raw state -> the (action, label, icon) buttons that are valid in it
_BUTTONS = {"enrolled": (("start", "Start", "la-play"),), "in_progress": (("pause", "Pause", "la-pause"),),
            "paused": (("resume", "Resume", "la-play"),)}
LEAVE = ("unenrol", "Leave", "la-sign-out-alt")


def percent(done: int, total: int) -> int:
    return round(100 * done / total) if total else 0


@dataclass(frozen=True)
class Button:
    action: str
    label: str
    icon: str


@dataclass(frozen=True)
class Learner:
    """The signed-in learner's standing in one course."""

    label: str
    done: int
    total: int
    percent: int
    done_ids: frozenset[str]
    buttons: list[Button]


def learner(progress: Progress, base: str) -> Learner:
    wanted = [] if progress.label == "Completed" else _BUTTONS[progress.enrolment.state]
    buttons = [Button(f"{base}/{action}", label, icon) for action, label, icon in (*wanted, LEAVE)]
    return Learner(progress.label, progress.done, progress.total, percent(progress.done, progress.total),
                   progress.done_ids, buttons)


@dataclass(frozen=True)
class LearningLine:
    title: str
    author: str
    label: str
    done: int
    total: int
    percent: int
    view: str
    leave: str


def mine(rows: list[LearningRow], names: dict[str, str]) -> list[LearningLine]:
    return [LearningLine(row.course.title, names.get(row.course.owner_id, FORMER), row.label, row.done, row.total,
                         percent(row.done, row.total), f"{PATH}/{row.course.id}", f"{PATH}/{row.course.id}/unenrol")
            for row in rows]
