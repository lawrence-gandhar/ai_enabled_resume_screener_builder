"""A closed attempt's review: the answers with where each came from. Used only once the attempt is closed."""

from dataclasses import dataclass

from ui_kit import AnswerReview, QuizQuestion

from app.module import QuestionView, ReviewItem
from app.modules.staff_learning.presenters.tests import plural

NOT_RECORDED = "Source not recorded"


@dataclass(frozen=True)
class Reviewed:
    answer: AnswerReview
    quote: str
    passage: str
    source: str


def quiz(rows: list[QuestionView], save_url: str) -> list[QuizQuestion]:
    """The questions to answer: nothing here says which option is right."""
    return [QuizQuestion(row.id, number, row.text, plural(row.marks, "mark"), row.options, row.chosen, save_url)
            for number, row in enumerate(rows, 1)]


def review(items: list[ReviewItem]) -> list[Reviewed]:
    return [Reviewed(
        AnswerReview(number, item.text, item.options, item.chosen, item.correct,
                     f"{item.marks if item.chosen == item.correct else 0} of {plural(item.marks, 'mark')}"),
        item.quote, item.passage, f"From {item.document_name}" if item.document_name else NOT_RECORDED)
        for number, item in enumerate(items, 1)]
