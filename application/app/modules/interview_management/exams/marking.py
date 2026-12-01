"""Choosing, shuffling and marking the questions of an attempt."""

import random

from app.modules.interview_management.models import Attempt, AttemptQuestion, Question
from app.modules.interview_management.questions.labels import without_labels


def draw(questions: list[Question], count: int, rng: random.Random) -> list[dict]:
    """That many of the questions in random order, each with its options shuffled."""
    drawn = []
    for question in rng.sample(questions, count):
        options = without_labels(question.options)
        order = rng.sample(range(len(options)), len(options))
        drawn.append({"text": question.text, "options": [options[i] for i in order],
                      "correct": order.index(question.correct), "marks": question.marks})
    return drawn


def rating_tenths(marks: int, total: int) -> int:
    """Marks out of ten in tenths, rounded half up: 2 of 3 is 67, shown as 6.7."""
    return (marks * 200 + total) // (2 * total) if total else 0


def passed(attempt: Attempt) -> bool:
    """The rating as shown decides it."""
    return attempt.rating_tenths is not None and attempt.rating_tenths >= attempt.pass_rating * 10


def score(rows: list[AttemptQuestion], total: int) -> dict[str, int]:
    """No negative marks, and nothing for a question left unanswered."""
    marks = sum(row.marks for row in rows if row.chosen == row.correct)
    return {"marks": marks, "rating_tenths": rating_tenths(marks, total)}
