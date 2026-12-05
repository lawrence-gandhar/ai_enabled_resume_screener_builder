"""The learning pages as plain rows for their templates."""

from dataclasses import dataclass

from ui_kit import Action, Actions, Badge, Column, Table

from app.modules.academy.learning.service import LearningRow, Progress
from app.modules.academy.presenters.courses import FORMER, PATH

NOTICES = {"enrolled": "You are enrolled.", "started": "Course started.", "paused": "Course paused.",
           "resumed": "Course resumed.", "left": "You left the course."}
# raw state -> the (action, label, icon) buttons that are valid in it
LEAVE_ASKS = "Leave this course?"
_BUTTONS = {"enrolled": (("start", "Start", "la-play"),), "in_progress": (("pause", "Pause", "la-pause"),),
            "paused": (("resume", "Resume", "la-play"),)}
LEAVE = ("unenrol", "Leave", "la-sign-out-alt", LEAVE_ASKS)


def percent(done: int, total: int) -> int:
    return round(100 * done / total) if total else 0


@dataclass(frozen=True)
class Button:
    action: str
    label: str
    icon: str
    confirm: str = ""  # asked before posting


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
    buttons = [Button(f"{base}/{action}", label, icon, *ask) for action, label, icon, *ask in (*wanted, LEAVE)]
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


LEARNING = "learning-table"


def mine_table(lines: list[LearningLine], empty: str) -> Table:
    """My Learning: the state as a badge, the progress as a caption, Open and Leave as icons."""
    columns = [Column("title", "Course"), Column("author", "Author"), Column("state", "State"),
               Column("progress", "Progress"), Column("actions", "")]
    return Table(LEARNING, columns, [
        {"title": line.title, "author": line.author, "state": Badge(line.label),
         "progress": f"{line.done} of {line.total} lessons \u00b7 {line.percent}%",
         "actions": Actions([Action("Open", "la-book-open", href=line.view),
                             Action("Leave", "la-sign-out-alt", post=line.leave, target=f"#{LEARNING}",
                                    confirm=LEAVE_ASKS)])} for line in lines], empty)
