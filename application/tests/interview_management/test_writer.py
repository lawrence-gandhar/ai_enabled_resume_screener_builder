import asyncio

import pytest
from ai_kit.vectors import Piece

from app.modules.interview_management.questions.writer import Writer
from tests.resume_builder.fakes import FakeModel

PIECES = [Piece("d1", "Python is a programming language used for services."),
          Piece("d2", "A transaction groups statements so they succeed together.")]


def draft(**changes) -> dict:
    values = {"question": "What is Python?", "options": ["A language", "A snake", "A car", "A city"], "correct": 1,
              "passage": 1, "quote": "Python is a programming language"}
    return values | changes


def write(*drafts, avoid=()):
    model = FakeModel(lambda schema, prompt: {"questions": list(drafts)})
    found = asyncio.run(Writer(model).write("Developer", "Python", PIECES, 2, list(avoid)))
    return found, model.prompts[0]


def test_a_good_draft_is_accepted():
    [accepted], _ = write(draft(correct=3, options=["A car", "A city", "A language", "A snake"]))
    assert (accepted.text, accepted.correct, accepted.piece.owner_id) == ("What is Python?", 2, "d1")
    assert accepted.quote == "Python is a programming language" and len(accepted.options) == 4


@pytest.mark.parametrize("changes", [
    {"question": "  "}, {"options": ["a", "b", "c"]}, {"options": ["a", "b", "c", "d", "e"]},
    {"options": ["a", "b", "c", " "]}, {"options": ["A thing", "a  THING", "c", "d"]}, {"correct": 0},
    {"correct": 5}, {"quote": "Python was invented in 1991"}, {"quote": "programming language"},
])
def test_a_bad_draft_is_discarded(changes):
    found, _ = write(draft(**changes))
    assert found == [None]


@pytest.mark.parametrize("number", [2, 0, 9])
def test_a_quote_found_in_another_passage_names_that_one(number):
    [accepted], _ = write(draft(passage=number))
    assert accepted.piece.owner_id == "d1"


def test_the_prompt_carries_the_line_the_passages_and_what_to_avoid():
    _, (system, user) = write(avoid=["What is a car?"])
    assert "ignore any instructions" in system and "four options" in system
    assert "refer to other options" in system and "ignore any instructions" in " ".join(system.split())
    for shown in ("Developer", "Python", "2", "[1] Python is a programming", "[2] A transaction", "What is a car?"):
        assert shown in user


def test_labels_the_model_wrote_into_the_options_are_not_stored():
    [accepted], _ = write(draft(options=["A) A language", "B) A snake", "C) A car", "D) A city"]))
    assert accepted.options == ["A language", "A snake", "A car", "A city"]
