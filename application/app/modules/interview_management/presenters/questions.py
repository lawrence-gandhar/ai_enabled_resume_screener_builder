"""Questions and the runs that write them as data for the shared components."""

from ai_kit.jobs import ACTIVE, is_busy
from ui_kit import Action, Actions, Badge, Field, QuestionCard

from app.modules.interview_management.errors import message
from app.modules.interview_management.models import GenerationRun, Question

STATUSES = {"draft": Badge("Draft", "warning"), "approved": Badge("Approved", "success"),
            "rejected": Badge("Rejected", "neutral")}
REGION = "#questions-region"
LETTERS = "ABCD"


def card(path: str, question: Question, back: dict[str, str]) -> QuestionCard:
    base = f"{path}/{question.id}"
    actions = []
    if question.status != "approved":
        actions.append(Action("Approve", "la-check", post=f"{base}/approve", target=REGION, values=back))
    actions.append(Action("Edit", "la-pen", get=f"{base}/edit?status={back['status']}&page={back['page']}"))
    if question.status != "rejected":
        actions.append(Action("Reject", "la-times", post=f"{base}/reject", target=REGION, values=back))
    marks = f"{question.marks} mark{'s' if question.marks > 1 else ''}"
    source = question.document_name + ("" if question.document_id else " (source removed)")
    return QuestionCard(question.id, question.text, question.options, question.correct,
                        f"{question.line} · {marks}", question.quote, source, question.passage,
                        STATUSES[question.status], Actions(actions))


def run_summary(run: GenerationRun | None) -> tuple[str, str] | None:
    """What the latest run is doing or did, and its tone. A busy one is shown as progress."""
    if run is None:
        return None
    counts = f"{run.added} of {run.requested}"
    if is_busy(run):
        return f"Writing questions: {counts} added, {run.discarded} discarded", "busy"
    if run.status in ACTIVE:
        return f"Writing stopped after {counts}. Press Generate again.", "warning"
    if run.status == "failed":
        return f"{message(run.error_code)} Added {counts}.", "danger"
    done = f"Added {counts}. {run.discarded} discarded."
    if run.added >= run.requested:
        return done, "success"
    return f"{done} The model did not give enough usable questions; press Generate again for the rest.", "warning"


def count_field() -> Field:
    return Field("count", "How many questions", "number", "10", required=True, help="From 1 to 50.")


def edit_fields(values: dict[str, str], errors: dict[str, str]) -> list[Field]:
    def field(name: str, label: str, kind: str = "text", **extra) -> Field:
        return Field(name, label, kind, values.get(name, ""), error=errors.get(name, ""), **extra)

    return [field("text", "Question", "textarea"),
            *[field(f"option_{n}", f"Option {letter}") for n, letter in enumerate(LETTERS)],
            field("correct", "Correct option", "select",
                  options=[(str(n), f"Option {letter}") for n, letter in enumerate(LETTERS)]),
            field("marks", "Marks", "number")]


def edit_values(question: Question) -> dict[str, str]:
    options = {f"option_{n}": option for n, option in enumerate(question.options)}
    return options | {"text": question.text, "correct": str(question.correct), "marks": str(question.marks)}
