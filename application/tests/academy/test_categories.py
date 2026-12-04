import pytest
from ai_kit.errors import Rejected

from app.modules.academy.errors import message
from app.modules.academy.models import Category, Course


async def make(s, name, parent_id="", active=True, sort=0):
    category = Category(name=name, parent_id=parent_id, active=active, sort=sort)
    await s.repository.add(category)
    return category.id


def test_choices_list_childless_parents_and_children_with_their_parent(run):
    async def scenario(s):
        tech = await make(s, "Tech", sort=1)
        await make(s, "Python", tech, sort=2)
        await make(s, "Go", tech, sort=1)
        labels = [choice.label for choice in await s.categories.choices()]
        assert labels == ["General", "Tech / Go", "Tech / Python"]

    run(scenario)


def test_a_parent_with_children_is_not_a_choice(run):
    async def scenario(s):
        tech = await make(s, "Tech")
        await make(s, "Python", tech)
        assert tech not in [choice.id for choice in await s.categories.choices()]

    run(scenario)


def test_a_parent_whose_children_are_all_inactive_is_not_selectable(run):
    async def scenario(s):
        tech = await make(s, "Tech")
        await make(s, "Python", tech, active=False)
        assert tech not in [choice.id for choice in await s.categories.choices()]

    run(scenario)


def test_labels_cover_every_category_with_its_parent(run):
    async def scenario(s):
        tech = await make(s, "Tech")
        off = await make(s, "Python", tech, active=False)
        assert (await s.categories.labels())[off] == "Tech / Python"
        assert (await s.categories.labels())[s.general] == "General"

    run(scenario)


def test_an_inactive_category_is_not_a_choice(run):
    async def scenario(s):
        off = await make(s, "Off", active=False)
        assert off not in [choice.id for choice in await s.categories.choices()]

    run(scenario)


def test_a_child_of_an_inactive_parent_is_not_a_choice(run):
    async def scenario(s):
        tech = await make(s, "Tech", active=False)
        child = await make(s, "Python", tech)
        assert child not in [choice.id for choice in await s.categories.choices()]

    run(scenario)


def test_create_stores_the_category(run):
    async def scenario(s):
        made = await s.courses.create("a", "Ann", "T", "", s.general)
        assert made.category_id == s.general
        assert await s.categories.name_of(s.general) == "General"

    run(scenario)


def test_create_in_a_deactivated_category_is_refused_and_stores_nothing(run):
    async def scenario(s):
        off = await make(s, "Off", active=False)
        with pytest.raises(Rejected) as refusal:
            await s.courses.create("a", "Ann", "T", "", off)
        assert refusal.value.code == "bad_category"
        assert message("bad_category") == "Choose an active category for the course."
        assert await s.repository.find(Course) == []

    run(scenario)


def test_create_with_an_unknown_category_id_is_refused(run):
    async def scenario(s):
        for bad in ("nope", ""):
            with pytest.raises(Rejected) as refusal:
                await s.courses.create("a", "Ann", "T", "", bad)
            assert refusal.value.code == "bad_category"

    run(scenario)


def test_create_in_a_parent_that_has_children_is_refused(run):
    async def scenario(s):
        tech = await make(s, "Tech")
        await make(s, "Python", tech)
        with pytest.raises(Rejected) as refusal:
            await s.courses.create("a", "Ann", "T", "", tech)
        assert refusal.value.code == "bad_category"

    run(scenario)


def test_update_keeps_a_deactivated_category_that_is_unchanged(run):
    async def scenario(s):
        made = await s.courses.create("a", "Ann", "T", "", s.general)
        await s.repository.change(Category, s.general, active=False)
        changed = await s.courses.update("a", "Ann", made.id, "T2", "", s.general)
        assert changed.title == "T2" and changed.category_id == s.general

    run(scenario)


def test_update_to_a_deactivated_category_is_refused(run):
    async def scenario(s):
        made = await s.courses.create("a", "Ann", "T", "", s.general)
        off = await make(s, "Off", active=False)
        with pytest.raises(Rejected) as refusal:
            await s.courses.update("a", "Ann", made.id, "T2", "", off)
        assert refusal.value.code == "bad_category"

    run(scenario)


def test_name_of_unknown_is_empty(run):
    async def scenario(s):
        assert await s.categories.name_of("nope") == ""
        assert await s.categories.name_of("") == ""

    run(scenario)
