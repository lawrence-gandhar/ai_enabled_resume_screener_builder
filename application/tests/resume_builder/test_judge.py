import asyncio
import re

from ai_kit.llm.gateway import _require_everything

from app.modules.resume_builder.matching.judge import Judge, judgement_for

TEXT = "Built payment APIs in Python"
CRITERIA = [{"text": f"Criterion {n}", "kind": "must"} for n in range(1, 4)]


class Model:
    """Answers the numbered criteria it is shown, except those `skip` says it leaves out on its first `empty` asks."""

    def __init__(self, empty: int = 0) -> None:
        self.empty, self.asked, self.schemas = empty, [], []

    async def generate(self, system, user, schema):
        numbers = [int(n) for n in re.findall(r"^(\d+)\. ", user, re.MULTILINE)]
        self.asked.append(numbers)
        self.schemas.append(schema)
        if len(self.asked) <= self.empty:
            return schema.model_validate({"verdicts": []})
        return schema.model_validate({"verdicts": [
            {"criterion": n, "verdict": "met", "quote": "payment APIs"} for n in numbers]})


def assess(model, criteria=CRITERIA):
    return asyncio.run(Judge(model).assess(criteria, TEXT))


def test_the_schema_asks_for_exactly_the_batch_size_and_its_numbers():
    schema = _require_everything(judgement_for(3).model_json_schema())
    assert schema["properties"]["verdicts"]["minItems"] == 3 and schema["properties"]["verdicts"]["maxItems"] == 3
    assert schema["$defs"]["JudgedCriterion"]["properties"]["criterion"]["enum"] == [1, 2, 3]
    assert judgement_for(3).__name__ == "Judgement"


def test_the_schema_sent_matches_the_number_of_criteria_asked():
    model = Model()
    assess(model)
    assert model.schemas == [judgement_for(3)]


def test_an_empty_reply_is_asked_again_and_then_answers_every_criterion():
    model = Model(empty=1)
    verdicts = assess(model)
    assert model.asked == [[1, 2, 3], [1, 2, 3]]
    assert [v.verdict for v in verdicts] == ["met", "met", "met"]


def test_only_the_criteria_still_unanswered_are_asked_the_second_time():
    class Partial(Model):
        async def generate(self, system, user, schema):
            if not self.asked:
                self.asked.append([1, 2, 3])
                return schema.model_validate({"verdicts": [{"criterion": 2, "verdict": "met", "quote": "Python"}]})
            return await super().generate(system, user, schema)

    model = Partial()
    verdicts = assess(model)
    assert model.asked == [[1, 2, 3], [1, 2]]
    assert [v.verdict for v in verdicts] == ["met", "met", "met"]


def test_a_model_that_never_answers_leaves_the_criteria_not_checked_after_two_asks():
    model = Model(empty=10)
    verdicts = assess(model)
    assert len(model.asked) == 2 and [v.verdict for v in verdicts] == ["not_checked"] * 3


def test_an_answer_for_a_number_that_was_not_asked_is_ignored():
    class Wild(Model):
        async def generate(self, system, user, schema):
            return schema.model_validate({"verdicts": [{"criterion": 99, "verdict": "met", "quote": "Python"}]})

    assert [v.verdict for v in assess(Wild(), CRITERIA[:1])] == ["not_checked"]
