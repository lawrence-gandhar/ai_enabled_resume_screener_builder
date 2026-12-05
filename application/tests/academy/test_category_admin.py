import pytest
from ai_kit.errors import Rejected

from app.modules.academy.errors import message


async def refused(coro) -> str:
    with pytest.raises(Rejected) as error:
        await coro
    return error.value.code


def test_add_a_parent_and_a_child(run):
    async def scenario(s):
        tech = await s.category_admin.add("Admin", " Tech ")
        child = await s.category_admin.add("Admin", "Python", tech.id)
        assert (tech.name, tech.parent_id, tech.active) == ("Tech", "", True)
        assert child.parent_id == tech.id
        nodes = await s.category_admin.tree()
        assert [(n.category.name, n.depth) for n in nodes] == [("General", 0), ("Tech", 0), ("Python", 1)]

    run(scenario)


def test_a_parent_must_be_a_known_top_level_category(run):
    async def scenario(s):
        tech = await s.category_admin.add("Admin", "Tech")
        child = await s.category_admin.add("Admin", "Python", tech.id)
        assert await refused(s.category_admin.add("Admin", "Deep", child.id)) == "bad_parent"
        assert await refused(s.category_admin.add("Admin", "Lost", "nope")) == "bad_parent"

    run(scenario)


def test_a_parent_with_courses_cannot_be_split(run):
    async def scenario(s):
        await s.courses.create("o", "Owner", "Title", "", s.general)
        assert await refused(s.category_admin.add("Admin", "Sub", s.general)) == "parent_has_courses"
        counts = await s.repository.category_course_counts()
        assert counts == {s.general: 1}
        assert [n.courses for n in await s.category_admin.tree()] == [1]

    run(scenario)


def test_the_name_must_not_be_blank(run):
    async def scenario(s):
        assert await refused(s.category_admin.add("Admin", "   ")) == "bad_name"
        assert await refused(s.category_admin.rename("Admin", s.general, " ")) == "bad_name"

    run(scenario)


def test_names_are_unique_among_siblings_ignoring_case(run):
    async def scenario(s):
        tech = await s.category_admin.add("Admin", "Tech")
        assert await refused(s.category_admin.add("Admin", "tech")) == "duplicate_name"
        other = await s.category_admin.add("Admin", "Ops")
        await s.category_admin.add("Admin", "Python", tech.id)
        await s.category_admin.add("Admin", "Python", other.id)  # another parent: fine

    run(scenario)


def test_rename_refuses_a_sibling_name_but_allows_a_new_case(run):
    async def scenario(s):
        tech = await s.category_admin.add("Admin", "Tech")
        assert await refused(s.category_admin.rename("Admin", tech.id, "general")) == "duplicate_name"
        renamed = await s.category_admin.rename("Admin", tech.id, "TECH")
        assert renamed.name == "TECH"

    run(scenario)


def test_move_swaps_siblings_and_edges_are_no_ops(run):
    async def scenario(s):
        a = await s.category_admin.add("Admin", "A")
        b = await s.category_admin.add("Admin", "B")
        names = lambda nodes: [n.category.name for n in nodes]
        assert names(await s.category_admin.tree()) == ["General", "A", "B"]
        assert await s.category_admin.move("Admin", b.id, "up") is True
        nodes = await s.category_admin.tree()
        assert names(nodes) == ["General", "B", "A"]
        assert [(n.can_move_up, n.can_move_down) for n in nodes] == [(False, True), (True, True), (True, False)]
        before = len(await s.audit.recent(50))
        assert await s.category_admin.move("Admin", s.general, "up") is True
        assert await s.category_admin.move("Admin", a.id, "down") is True
        assert names(await s.category_admin.tree()) == ["General", "B", "A"]
        assert len(await s.audit.recent(50)) == before

    run(scenario)


def test_move_works_when_sorts_are_equal(run):
    async def scenario(s):
        a = await s.category_admin.add("Admin", "A")
        b = await s.category_admin.add("Admin", "B")
        await s.repository.change(type(a), a.id, sort=0)
        await s.repository.change(type(b), b.id, sort=0)
        await s.category_admin.move("Admin", b.id, "up")
        assert [n.category.name for n in await s.category_admin.tree()] == ["B", "A", "General"]

    run(scenario)


def test_deactivating_a_parent_removes_its_children_from_the_choices(run):
    async def scenario(s):
        tech = await s.category_admin.add("Admin", "Tech")
        await s.category_admin.add("Admin", "Python", tech.id)
        labels = lambda: s.categories.choices()
        assert "Tech / Python" in [c.label for c in await labels()]
        assert (await s.category_admin.set_active("Admin", tech.id, False)).active is False
        assert "Tech / Python" not in [c.label for c in await labels()]
        nodes = await s.category_admin.tree()
        assert [(n.category.name, n.parent_active) for n in nodes if n.depth] == [("Python", False)]
        await s.category_admin.set_active("Admin", tech.id, True)
        assert "Tech / Python" in [c.label for c in await labels()]

    run(scenario)


def test_unknown_ids_are_reported(run):
    async def scenario(s):
        assert await s.category_admin.rename("Admin", "nope", "X") is None
        assert await s.category_admin.move("Admin", "nope", "up") is False
        assert await s.category_admin.set_active("Admin", "nope", False) is None

    run(scenario)


def test_each_change_is_audited_once(run):
    async def scenario(s):
        tech = await s.category_admin.add("Admin", "Tech")
        other = await s.category_admin.add("Admin", "Ops")
        await s.category_admin.rename("Admin", tech.id, "Tech 2")
        await s.category_admin.move("Admin", other.id, "up")
        await s.category_admin.set_active("Admin", tech.id, False)
        await s.category_admin.set_active("Admin", tech.id, True)
        actions = sorted(e.action for e in await s.audit.recent(50))
        assert actions == sorted(["category.create", "category.create", "category.rename", "category.move",
                                  "category.deactivate", "category.activate"])

    run(scenario)


def test_the_new_messages_are_worded():
    assert message("bad_name") == "Enter a category name."
    assert message("duplicate_name") == "A category with this name already exists here."
    assert message("bad_parent") == "Choose a top-level category as the parent."
    assert message("parent_has_courses").startswith("This category already has courses")
