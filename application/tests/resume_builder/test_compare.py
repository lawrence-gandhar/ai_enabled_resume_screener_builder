"""Putting candidates side by side for one requirement, from what is stored."""

from tests.resume_builder.test_batch_web import latest  # noqa: F401  (reused helper)
from tests.resume_builder.test_ratings import brain, choose, require, upload  # noqa: F401  brain is a fixture
from tests.resume_builder.test_web import (  # noqa: F401  app_client is a fixture
    app_client, choose_url, found, post_ids, ready_resume, titled)

REQUIREMENT = ("Builds APIs\nLeads people", "Mentors")


async def two_people(s, world, brain):
    """Asha builds APIs; Ben leads people; nobody can be shown to mentor."""
    asha = await upload(s, world, brain, "alpha", "Built payment APIs", "Mentored juniors", email="asha@example.com")
    ben = await upload(s, world, brain, "beta", "Led a team", email="ben@example.com")
    brain_names(brain)
    requirement = await require(s, *REQUIREMENT)
    await choose(s, world, requirement, asha, ben)
    return requirement, asha, ben


def brain_names(brain):
    brain.cvs["beta"]["name"] = "Ben Ode"


def test_compare_has_one_row_per_criterion_must_first_with_verdict_and_quote(run, world, brain):
    async def scenario(s):
        requirement, asha, ben = await two_people(s, world, brain)
        return asha, ben, await s.matches.compare(requirement.id, [asha.person_id, ben.person_id])

    asha, ben, found_ = run(scenario)
    assert [(row.criterion, row.kind) for row in found_.rows] == [
        ("Builds APIs", "must"), ("Leads people", "must"), ("Mentors", "nice")]
    api = found_.rows[0].cells
    assert (api[asha.person_id].verdict, api[ben.person_id].verdict) == ("met", "not_met")
    assert api[asha.person_id].quote == "Built payment APIs"
    assert [c.person_id for c in found_.candidates] == [asha.person_id, ben.person_id]


def test_an_unchecked_criterion_is_not_shown_as_not_met(run, world, brain):
    async def scenario(s):
        brain.omit = {"Leads people"}
        requirement, asha, ben = await two_people(s, world, brain)
        return asha, await s.matches.compare(requirement.id, [asha.person_id, ben.person_id])

    asha, found_ = run(scenario)
    leads = next(row for row in found_.rows if row.criterion == "Leads people")
    assert {cell.verdict for cell in leads.cells.values()} == {"not_checked"}
    assert all(candidate.unchecked >= 1 for candidate in found_.candidates)
    assert "Leads people" not in found_.nobody


def test_only_this_and_nobody_summaries(run, world, brain):
    async def scenario(s):
        requirement, asha, ben = await two_people(s, world, brain)
        carol = await upload(s, world, brain, "gamma", "Wrote reports", email="carol@example.com")
        brain.cvs["gamma"]["name"] = "Carol Lim"
        await choose(s, world, requirement, carol)
        return asha, ben, await s.matches.compare(requirement.id, [asha.person_id, ben.person_id, carol.person_id])

    asha, ben, found_ = run(scenario)
    assert found_.only_this[asha.person_id] == ["Builds APIs"]
    assert found_.only_this[ben.person_id] == ["Leads people"]
    assert found_.only_this[found_.candidates[2].person_id] == []
    assert found_.nobody == ["Mentors"]  # checked on all three, met by none


def test_comparing_never_calls_the_model(run, world, brain):
    async def scenario(s):
        requirement, asha, ben = await two_people(s, world, brain)
        before = len(brain.judged) + len(world.model.prompts)
        await s.matches.compare(requirement.id, [asha.person_id, ben.person_id])
        return before, len(brain.judged) + len(world.model.prompts)

    before, after = run(scenario)
    assert before == after


def test_duplicates_count_once_and_unknown_or_unrated_people_are_left_out(run, world, brain):
    async def scenario(s):
        requirement, asha, ben = await two_people(s, world, brain)
        unrated = await upload(s, world, brain, "delta", "Wrote reports", email="dan@example.com")
        brain.cvs["delta"]["name"] = "Dan Roe"
        return asha, await s.matches.compare(
            requirement.id, [asha.person_id, asha.person_id, ben.person_id, unrated.person_id, "0" * 32])

    asha, found_ = run(scenario)
    assert [c.person_id for c in found_.candidates] == [asha.person_id, found_.candidates[1].person_id]
    assert len(found_.candidates) == 2 and len(found_.left_out) == 2


def test_the_page_needs_two_to_five_people(app_client, world):
    resume = ready_resume(app_client, world)
    requirement = titled(app_client, "API role", "Builds APIs")
    post_ids(app_client, choose_url(resume), requirement)
    base = f"/requirements/{requirement}/compare"
    for query in ("", f"?people={resume.person_id}", "?" + "&".join(f"people={n:032x}" for n in range(6))):
        sent = app_client.get(base + query, follow_redirects=False)
        assert sent.status_code in (302, 303, 307) and "notice=compare_count" in sent.headers["location"]


def test_the_page_shows_the_matrix_and_the_decision_note(app_client, world):
    first = ready_resume(app_client, world)
    second = ready_resume(app_client, world, "Ben Ode", "ben@example.com", "Java at Globex", filename="ben.pdf")
    requirement = titled(app_client, "API role", "Builds APIs")
    post_ids(app_client, choose_url(first), requirement)
    post_ids(app_client, choose_url(second), requirement)
    from tests.resume_builder.test_web import work
    work(app_client, world)
    page = app_client.get(f"/requirements/{requirement}/compare?people={first.person_id}&people={second.person_id}")
    assert page.status_code == 200
    text = page.text
    assert "Builds APIs" in text and "Asha Rao" in text and "Ben Ode" in text
    assert "support a person" in text and "gender" not in text.lower() and "nationality" not in text.lower()
