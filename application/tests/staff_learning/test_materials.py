from app.module import StudyDocument


def _docs(s):
    s.gateway.docs = [StudyDocument("d1", "One.pdf", ("a",)), StudyDocument("d2", "Two.pdf", ("a", "b")),
                      StudyDocument("d3", "Orphan.pdf", ())]
    s.gateway.files = {"d1": ("One.pdf", b"1"), "d2": ("Two.pdf", b"2"), "d3": ("Orphan.pdf", b"3")}


def test_nothing_visible_until_flagged(run):
    async def scenario(s):
        _docs(s)
        assert await s.materials.visible("req:a") == []
        await s.materials.set_visible("admin", ["d2", "d3"])
        assert [d.id for d in await s.materials.visible("req:a")] == ["d2"]
        assert [d.id for d in await s.materials.visible("req:b")] == ["d2"]
        await s.materials.set_visible("admin", ["d1"])
        assert [d.id for d in await s.materials.visible("req:b")] == []
        assert [d.id for d in await s.materials.visible("req:a")] == ["d1"]
        assert await s.materials.visible("req:zzz") == []
        assert [e.action for e in await s.audit.recent(10)].count("material.visibility") == 2

    run(scenario)


def test_download_refused_when_hidden_or_deleted_or_unlinked(run):
    async def scenario(s):
        _docs(s)
        assert await s.materials.download("d1") is None  # hidden
        await s.materials.set_visible("admin", ["d1", "d2", "d3", "gone"])
        assert await s.materials.download("d1") == ("One.pdf", b"1")
        assert await s.materials.download("d3") is None  # linked to no domain
        assert await s.materials.download("gone") is None  # not a known document
        del s.gateway.files["d2"]
        assert await s.materials.download("d2") is None  # deleted

    run(scenario)
