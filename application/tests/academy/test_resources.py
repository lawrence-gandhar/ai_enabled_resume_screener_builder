import pytest
from ai_kit.errors import Rejected

from app.modules.academy.errors import message

PDF = b"%PDF-1.4 x"


def stored(world):
    return list(world.folder.glob("*")) if world.folder.exists() else []


def test_add_file_stores_the_pdf_and_lists_it_for_its_owner(run):
    async def scenario(s):
        made = await s.resources.add_file("a", "Ann", "Notes", "d", "../dir/n.pdf", PDF, 5)
        mine = await s.resources.mine("a")
        assert [(r.id, r.kind, r.filename, r.size, r.url, r.shared) for r in mine] == [
            (made.id, "file", "n.pdf", len(PDF), "", False)]
        assert s.files.read(made.id) == PDF
        assert await s.resources.mine("b") == []

    run(scenario)


def test_add_file_refuses_a_non_pdf_a_fake_pdf_name_and_a_too_large_file(run):
    async def scenario(s):
        with pytest.raises(Rejected) as fake:
            await s.resources.add_file("a", "Ann", "T", "", "x.pdf", b"hello", 5)
        assert fake.value.code == "not_pdf"
        with pytest.raises(Rejected) as big:
            await s.resources.add_file("a", "Ann", "T", "", "x.pdf", PDF + b"0" * (1024 * 1024), 1)
        assert big.value.code == "too_large"
        assert await s.resources.mine("a") == []
        assert stored(s) == []

    run(scenario)


def test_add_file_and_link_refuse_an_empty_title(run):
    async def scenario(s):
        with pytest.raises(Rejected) as file:
            await s.resources.add_file("a", "Ann", "   ", "", "x.pdf", PDF, 5)
        with pytest.raises(Rejected) as link:
            await s.resources.add_link("a", "Ann", "   ", "", "https://x.org")
        assert (file.value.code, link.value.code) == ("bad_title", "bad_title")
        assert await s.resources.mine("a") == [] and stored(s) == []

    run(scenario)


@pytest.mark.parametrize("url", ["https://x.org/a", "http://x.org"])
def test_add_link_accepts_http_and_https(run, url):
    async def scenario(s):
        made = await s.resources.add_link("a", "Ann", "Site", "d", url)
        assert (made.kind, made.url, made.filename, made.size) == ("link", url, "", 0)

    run(scenario)


@pytest.mark.parametrize("url", ["javascript:alert(1)", "ftp://x.org", "//x.org", "x.org", "https://", "http://:80", "https://@",
                                 "http://user@/x", "http://[bad"])
def test_add_link_refuses_everything_else(run, url):
    async def scenario(s):
        with pytest.raises(Rejected) as error:
            await s.resources.add_link("a", "Ann", "Site", "", url)
        assert error.value.code == "bad_link"
        assert await s.resources.mine("a") == []

    run(scenario)


def test_private_resources_are_invisible_to_other_staff_and_shared_ones_are_readable(run):
    async def scenario(s):
        made = await s.resources.add_file("a", "Ann", "T", "", "n.pdf", PDF, 5)
        assert await s.resources.visible("b", made.id) is None
        assert await s.resources.download("b", made.id) is None
        assert (await s.resources.download("a", made.id)) == ("n.pdf", PDF)
        await s.resources.update("a", "Ann", made.id, "T", "", "", True)
        assert (await s.resources.visible("b", made.id)).id == made.id
        assert await s.resources.download("b", made.id) == ("n.pdf", PDF)
        await s.resources.update("a", "Ann", made.id, "T", "", "", False)
        assert await s.resources.visible("b", made.id) is None
        assert await s.resources.download("b", made.id) is None

    run(scenario)


def test_download_is_for_files_only(run):
    async def scenario(s):
        made = await s.resources.add_link("a", "Ann", "T", "", "https://x.org")
        assert await s.resources.download("a", made.id) is None
        assert await s.resources.download("a", "missing") is None

    run(scenario)


def test_shared_by_others_lists_only_other_peoples_shared_resources(run):
    async def scenario(s):
        mine_shared = await s.resources.add_link("a", "Ann", "Mine", "", "https://x.org")
        theirs_shared = await s.resources.add_link("b", "Bo", "Theirs", "", "https://y.org")
        await s.resources.add_link("b", "Bo", "Private", "", "https://z.org")
        await s.resources.update("a", "Ann", mine_shared.id, "Mine", "", "https://x.org", True)
        await s.resources.update("b", "Bo", theirs_shared.id, "Theirs", "", "https://y.org", True)
        assert [r.title for r in await s.resources.shared_by_others("a")] == ["Theirs"]

    run(scenario)


def test_only_the_owner_can_update_or_delete(run):
    async def scenario(s):
        made = await s.resources.add_file("a", "Ann", "T", "d", "n.pdf", PDF, 5)
        assert await s.resources.update("b", "Bo", made.id, "Hacked", "", "", True) is None
        assert await s.resources.delete("b", "Bo", made.id) is False
        kept = (await s.resources.mine("a"))[0]
        assert (kept.title, kept.shared) == ("T", False)
        assert s.files.read(made.id) == PDF

    run(scenario)


def test_delete_removes_the_row_and_the_file(run):
    async def scenario(s):
        made = await s.resources.add_file("a", "Ann", "T", "", "n.pdf", PDF, 5)
        assert await s.resources.delete("a", "Ann", made.id) is True
        assert await s.resources.mine("a") == [] and stored(s) == []
        assert await s.resources.delete("a", "Ann", made.id) is False

    run(scenario)


def test_update_changes_title_description_and_link_url_but_not_a_files_kind(run):
    async def scenario(s):
        link = await s.resources.add_link("a", "Ann", "Old", "", "https://x.org")
        file = await s.resources.add_file("a", "Ann", "F", "", "n.pdf", PDF, 5)
        changed = await s.resources.update("a", "Ann", link.id, "New", "About", "https://y.org", False)
        assert (changed.title, changed.description, changed.url) == ("New", "About", "https://y.org")
        kept = await s.resources.update("a", "Ann", file.id, "F2", "", "https://evil.org", False)
        assert (kept.kind, kept.url, kept.title) == ("file", "", "F2")
        with pytest.raises(Rejected) as error:
            await s.resources.update("a", "Ann", link.id, "New", "", "javascript:alert(1)", False)
        assert error.value.code == "bad_link"
        with pytest.raises(Rejected) as error:
            await s.resources.update("a", "Ann", file.id, " ", "", "", False)
        assert error.value.code == "bad_title"

    run(scenario)


def test_each_change_is_audited_with_the_actor_label(run):
    async def scenario(s):
        made = await s.resources.add_link("a", "Ann", "T", "", "https://x.org")
        await s.resources.update("a", "Ann", made.id, "T2", "", "https://x.org", False)
        await s.resources.delete("a", "Ann", made.id)
        events = [(e.actor, e.action) for e in await s.audit.recent(10)]
        assert sorted(events) == [("Ann", "resource.add"), ("Ann", "resource.delete"), ("Ann", "resource.update")]

    run(scenario)


def test_a_failed_database_write_leaves_no_stray_file(run):
    async def scenario(s):
        async def boom(*rows):
            raise RuntimeError("database down")

        s.repository.add = boom
        with pytest.raises(RuntimeError):
            await s.resources.add_file("a", "Ann", "T", "", "n.pdf", PDF, 5)
        assert stored(s) == []

    run(scenario)


def test_messages_have_the_academy_wording_and_fall_back_to_the_shared_ones():
    assert message("bad_title") == "Give the resource a title."
    assert message("bad_link") == "Enter a link starting with http:// or https://."
    assert message("not_pdf")


def test_download_of_a_file_whose_stored_copy_is_missing_gives_none(run):
    async def scenario(s):
        made = await s.resources.add_file("a", "Ann", "T", "", "n.pdf", PDF, 5)
        s.files.delete(made.id)
        assert await s.resources.download("a", made.id) is None

    run(scenario)


def test_a_resource_used_by_a_published_course_is_visible_and_downloadable_to_others_until_unpublished(run):
    async def scenario(s):
        made = await s.resources.add_file("a", "Ann", "N", "", "n.pdf", PDF, 5)
        course = (await s.courses.create("a", "Ann", "C", "", s.general)).id
        await s.courses.add_lesson("a", "Ann", course, "L", "", made.id)
        assert await s.resources.visible("b", made.id) is None  # draft course
        await s.courses.publish("a", "Ann", course)
        assert (await s.resources.visible("b", made.id)).id == made.id
        assert await s.resources.download("b", made.id) == ("n.pdf", PDF)
        await s.courses.unpublish("a", "Ann", course)
        assert await s.resources.visible("b", made.id) is None
        assert await s.resources.download("b", made.id) is None
        await s.resources.update("a", "Ann", made.id, "N", "", "", True)
        assert (await s.resources.visible("b", made.id)).id == made.id

    run(scenario)


def test_a_resource_used_by_a_lesson_cannot_be_deleted(run):
    async def scenario(s):
        made = await s.resources.add_file("a", "Ann", "N", "", "n.pdf", PDF, 5)
        course = (await s.courses.create("a", "Ann", "C", "", s.general)).id
        used = await s.courses.add_lesson("a", "Ann", course, "L", "", made.id)
        assert await s.resources.delete("b", "Bob", made.id) is False
        with pytest.raises(Rejected) as error:
            await s.resources.delete("a", "Ann", made.id)
        assert error.value.code == "in_use"
        assert [r.id for r in await s.resources.mine("a")] == [made.id] and s.files.read(made.id) == PDF
        await s.courses.update_lesson("a", "Ann", course, used.id, "L", "note", "")
        assert await s.resources.delete("a", "Ann", made.id) is True
        assert await s.resources.mine("a") == [] and stored(s) == []

    run(scenario)


def test_a_resource_in_a_course_the_learner_is_enrolled_in_stays_visible_after_unpublish_but_not_after_leaving(run):
    async def scenario(s):
        made = await s.resources.add_file("a", "Ann", "N", "", "n.pdf", PDF, 5)
        course = (await s.courses.create("a", "Ann", "C", "", s.general)).id
        await s.courses.add_lesson("a", "Ann", course, "L", "", made.id)
        await s.courses.publish("a", "Ann", course)
        await s.learning.enrol("b", "Bob", course)
        await s.courses.unpublish("a", "Ann", course)
        assert (await s.resources.visible("b", made.id)).id == made.id
        assert await s.resources.download("b", made.id) == ("n.pdf", PDF)
        assert await s.resources.visible("c", made.id) is None
        await s.learning.unenrol("b", "Bob", course)
        assert await s.resources.visible("b", made.id) is None

    run(scenario)
