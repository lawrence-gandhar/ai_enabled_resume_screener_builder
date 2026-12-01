"""Choosing, shuffling and marking questions: no database."""

import random

import pytest

from app.modules.interview_management.exams.marking import draw, passed, rating_tenths
from app.modules.interview_management.models import Attempt, Question
from app.modules.interview_management.questions.labels import without_labels

OPTIONS = ["right", "wrong one", "wrong two", "wrong three"]


def question(number: int, options=OPTIONS, correct=0, marks=1) -> Question:
    return Question(text=f"Q{number}", options=list(options), correct=correct, marks=marks)


def test_shuffled_options_keep_the_right_one_correct():
    positions = set()
    for seed in range(200):
        [drawn] = draw([question(1, correct=2)], 1, random.Random(seed))
        assert sorted(drawn["options"]) == sorted(OPTIONS)
        assert drawn["options"][drawn["correct"]] == "wrong two"
        positions.add(drawn["correct"])
    assert positions == {0, 1, 2, 3}


def test_the_wanted_number_is_drawn_without_repeats_in_varying_order():
    bank = [question(n, marks=n + 1) for n in range(8)]
    seen = set()
    for seed in range(50):
        drawn = draw(bank, 5, random.Random(seed))
        texts = [d["text"] for d in drawn]
        assert len(texts) == 5 and len(set(texts)) == 5
        assert all(d["marks"] == int(d["text"][1:]) + 1 for d in drawn)
        seen.add(tuple(texts))
    assert len(seen) > 40 and bank[0].options == OPTIONS


@pytest.mark.parametrize(("marks", "total", "tenths"), [
    (1, 3, 33), (2, 3, 67), (13, 20, 65), (1, 8, 13), (0, 5, 0), (5, 5, 100), (0, 0, 0),
])
def test_ratings_round_half_up_to_one_decimal(marks, total, tenths):
    assert rating_tenths(marks, total) == tenths


@pytest.mark.parametrize(("tenths", "result"), [(69, False), (70, True), (71, True), (None, False)])
def test_the_pass_rating_itself_passes(tenths, result):
    assert passed(Attempt(rating_tenths=tenths, pass_rating=7)) is result


@pytest.mark.parametrize("written", [
    ["A) one", "B) two", "C) three", "D) four"],
    ["a. one", "b. two", "c. three", "d. four"],
    ["(A) one", "(B) two", "(C) three", "(D) four"],
    [" A: one", "B:  two", "C: three", "D: four"],
])
def test_labels_on_all_four_options_in_order_are_removed(written):
    assert without_labels(written) == ["one", "two", "three", "four"]


@pytest.mark.parametrize("options", [
    ["A. Smith", "Jones", "Lee", "Park"],
    ["B) one", "A) two", "C) three", "D) four"],
    ["A)one", "B)two", "C)three", "D)four"],
    ["A) ", "B) two", "C) three", "D) four"],
    ["a list", "b-tree", "c", "d"],
])
def test_other_options_are_left_as_they_are(options):
    assert without_labels(options) == options


def test_drawn_questions_lose_their_labels():
    labelled = ["A) right", "B) wrong one", "C) wrong two", "D) wrong three"]
    [drawn] = draw([question(1, labelled)], 1, random.Random(1))
    assert sorted(drawn["options"]) == sorted(OPTIONS) and drawn["options"][drawn["correct"]] == "right"
