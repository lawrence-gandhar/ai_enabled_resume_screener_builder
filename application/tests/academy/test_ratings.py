import pytest
from ai_kit.errors import Rejected

from app.modules.academy.errors import message
from app.modules.academy.ratings.service import average, text
from app.modules.academy.models import Rating


async def published_with_resource(s, owner="a"):
    """A published course by `owner` whose one lesson uses a resource of `owner`; returns (course_id, resource_id)."""
    resource = (await s.resources.add_link(owner, "Ann", "R", "", "https://example.com")).id
    course = (await s.courses.create(owner, "Ann", "C", "", s.general)).id
    await s.courses.add_lesson(owner, "Ann", course, "L", "n", resource)
    await s.courses.publish(owner, "Ann", course)
    return course, resource


@pytest.mark.parametrize(("total", "count", "avg", "shown"), [
    (0, 0, "", "No ratings yet"), (5, 1, "5.0", "5.0 (1)"), (13, 3, "4.3", "4.3 (3)"), (7, 2, "3.5", "3.5 (2)"),
    (9, 2, "4.5", "4.5 (2)"), (14, 3, "4.7", "4.7 (3)")])
def test_average_rounds_half_up_and_handles_none(total, count, avg, shown):
    assert average(total, count) == avg
    assert text(total, count) == shown


def test_an_enrolled_learner_can_rate_a_course_and_saving_again_replaces_it(run):
    async def scenario(s):
        course, _ = await published_with_resource(s)
        await s.learning.enrol("b", "Bob", course)
        assert await s.ratings.can_rate_course("b", course)
        first = await s.ratings.rate_course("b", "Bob", course, 4, "  good  ")
        assert (first.stars, first.comment, first.target_kind, first.target_id) == (4, "good", "course", course)
        second = await s.ratings.rate_course("b", "Bob", course, 2, "")
        assert second.id == first.id and (second.stars, second.comment) == (2, "")
        assert len(await s.repository.find(Rating)) == 1
        assert (await s.ratings.mine("b", "course", course)).stars == 2
        assert await s.ratings.mine("c", "course", course) is None

    run(scenario)


def test_a_learner_who_left_the_course_can_still_rate_and_change_the_rating(run):
    async def scenario(s):
        course, _ = await published_with_resource(s)
        await s.learning.enrol("b", "Bob", course)
        await s.ratings.rate_course("b", "Bob", course, 5, "")
        await s.learning.unenrol("b", "Bob", course)
        assert await s.ratings.can_rate_course("b", course)
        assert (await s.ratings.rate_course("b", "Bob", course, 3, "meh")).stars == 3
        assert len(await s.repository.find(Rating)) == 1

    run(scenario)


def test_the_author_and_a_participant_who_never_enrolled_cannot_rate_a_course(run):
    async def scenario(s):
        course, _ = await published_with_resource(s)
        await s.learning.enrol("b", "Bob", course)
        for who in ("a", "c"):
            assert not await s.ratings.can_rate_course(who, course)
            assert await s.ratings.rate_course(who, "X", course, 5, "") is None
        assert await s.ratings.rate_course("b", "Bob", "missing", 5, "") is None
        assert await s.repository.find(Rating) == []

    run(scenario)


@pytest.mark.parametrize("stars", [0, 6, -1])
def test_bad_stars_are_refused_and_nothing_is_saved(run, stars):
    async def scenario(s):
        course, resource = await published_with_resource(s)
        await s.learning.enrol("b", "Bob", course)
        for call in (s.ratings.rate_course("b", "Bob", course, stars, ""),
                     s.ratings.rate_resource("b", "Bob", course, resource, stars, "")):
            with pytest.raises(Rejected) as error:
                await call
            assert error.value.code == "bad_stars"
        assert message("bad_stars") == "Choose 1 to 5 stars."
        assert await s.repository.find(Rating) == []
        # eligibility is checked first, so an outsider just gets None
        assert await s.ratings.rate_course("c", "Cy", course, stars, "") is None

    run(scenario)


def test_a_resource_can_be_rated_through_a_course_that_uses_it(run):
    async def scenario(s):
        course, resource = await published_with_resource(s)
        await s.learning.enrol("b", "Bob", course)
        assert await s.ratings.can_rate_resource("b", course, resource)
        made = await s.ratings.rate_resource("b", "Bob", course, resource, 5, "great")
        assert (made.target_kind, made.target_id, made.stars) == ("resource", resource, 5)
        again = await s.ratings.rate_resource("b", "Bob", course, resource, 1, "")
        assert again.id == made.id and again.stars == 1
        await s.learning.unenrol("b", "Bob", course)
        assert await s.ratings.can_rate_resource("b", course, resource)

    run(scenario)


def test_a_resource_cannot_be_rated_by_its_owner_nor_through_a_course_without_a_lesson_for_it_nor_without_enrolment(run):
    async def scenario(s):
        course, resource = await published_with_resource(s)
        other = (await s.resources.add_link("a", "Ann", "O", "", "https://example.org")).id
        await s.learning.enrol("b", "Bob", course)
        assert await s.ratings.rate_resource("a", "Ann", course, resource, 5, "") is None
        assert await s.ratings.rate_resource("b", "Bob", course, other, 5, "") is None
        assert await s.ratings.rate_resource("c", "Cy", course, resource, 5, "") is None
        assert await s.ratings.rate_resource("b", "Bob", "missing", resource, 5, "") is None
        assert await s.ratings.rate_resource("b", "Bob", course, "missing", 5, "") is None
        # a learner of another course that does not use the resource cannot rate it through the first course
        elsewhere = (await s.courses.create("d", "Dee", "E", "", s.general)).id
        await s.courses.add_lesson("d", "Dee", elsewhere, "L", "n", "")
        await s.courses.publish("d", "Dee", elsewhere)
        await s.learning.enrol("c", "Cy", elsewhere)
        assert await s.ratings.rate_resource("c", "Cy", elsewhere, resource, 5, "") is None
        assert await s.ratings.rate_resource("c", "Cy", course, resource, 5, "") is None
        assert await s.repository.find(Rating) == []

    run(scenario)


def test_summaries_count_every_id_including_unrated_ones(run):
    async def scenario(s):
        course, resource = await published_with_resource(s)
        await s.learning.enrol("b", "Bob", course)
        await s.learning.enrol("c", "Cy", course)
        await s.ratings.rate_course("b", "Bob", course, 5, "")
        await s.ratings.rate_course("c", "Cy", course, 4, "")
        found = await s.ratings.summaries("course", [course, "none"])
        assert [(k, v.total, v.count, v.text) for k, v in found.items()] == [
            (course, 9, 2, "4.5 (2)"), ("none", 0, 0, "No ratings yet")]
        assert (await s.ratings.summaries("resource", [resource]))[resource].count == 0
        assert await s.ratings.summaries("course", []) == {}

    run(scenario)


def test_only_the_owner_gets_the_comments(run):
    async def scenario(s):
        course, resource = await published_with_resource(s)
        await s.learning.enrol("b", "Bob", course)
        await s.ratings.rate_course("b", "Bob", course, 5, "nice")
        await s.ratings.rate_resource("b", "Bob", course, resource, 3, "ok")
        mine = await s.ratings.comments("a", "course", course)
        assert [(c.rater_id, c.stars, c.comment) for c in mine] == [("b", 5, "nice")]
        assert mine[0].when is not None
        assert [(c.stars, c.comment) for c in await s.ratings.comments("a", "resource", resource)] == [(3, "ok")]
        for who in ("b", "c"):
            assert await s.ratings.comments(who, "course", course) is None
            assert await s.ratings.comments(who, "resource", resource) is None
        assert await s.ratings.comments("a", "course", "missing") is None
        assert await s.ratings.comments("a", "other", course) is None

    run(scenario)


def test_deleting_a_course_removes_its_ratings_and_deleting_a_resource_removes_its_ratings(run):
    async def scenario(s):
        course, resource = await published_with_resource(s)
        await s.learning.enrol("b", "Bob", course)
        await s.ratings.rate_course("b", "Bob", course, 5, "")
        await s.ratings.rate_resource("b", "Bob", course, resource, 4, "")
        await s.learning.unenrol("b", "Bob", course)
        await s.courses.unpublish("a", "Ann", course)
        await s.repository.delete_course(course)
        kept = await s.repository.find(Rating)
        assert [(r.target_kind, r.target_id) for r in kept] == [("resource", resource)]
        assert await s.resources.delete("a", "Ann", resource)
        assert await s.repository.find(Rating) == []

    run(scenario)


def test_rating_is_audited_with_the_actor_label(run):
    async def scenario(s):
        course, resource = await published_with_resource(s)
        await s.learning.enrol("b", "Bob", course)
        await s.ratings.rate_course("b", "Bob", course, 5, "")
        await s.ratings.rate_resource("b", "Bob", course, resource, 4, "")
        events = [(e.actor, e.action, e.target) for e in await s.audit.recent(20) if e.action.startswith("rating.")]
        assert sorted(events) == [("Bob", "rating.save", "C"), ("Bob", "rating.save", "R")]

    run(scenario)
