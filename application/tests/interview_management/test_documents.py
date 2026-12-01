import pytest
from ai_kit.errors import Rejected
from service_kit.errors import AppError

from app.modules.interview_management.errors import message
from app.modules.interview_management.models import Document, DocumentRequirement
from tests.resume_builder.fakes import blank_pdf, pdf

TEXT = "Python is a programming language used for services and data work."


async def upload(s, name="guide.pdf", text=TEXT):
    return await s.documents.upload("admin", name, pdf(text))


async def vectorized(s, world, document):
    queued = await s.documents.vectorize("admin", [document.id])
    while world.queue.jobs:
        kind, item = world.queue.jobs.pop(0)
        await s.run_job(kind, item)
    return queued, await s.documents.get(document.id)


def files(world):
    return list(world.settings.interview_files_path.glob("*"))


def test_uploading_stores_only(run, world):
    async def scenario(s):
        return await upload(s)

    document = run(scenario)
    assert (document.status, document.filename) == ("new", "guide.pdf")
    assert len(files(world)) == 1 and world.queue.jobs == [] and world.vectors.count(document.id) == 0


def test_the_same_file_is_refused(run, world):
    async def scenario(s):
        data = pdf(TEXT)
        await s.documents.upload("admin", "one.pdf", data)
        with pytest.raises(Rejected) as error:
            await s.documents.upload("admin", "two.pdf", data)
        return error.value.code, await s.documents.list()

    code, documents = run(scenario)
    assert code == "duplicate" and len(documents) == 1 and len(files(world)) == 1
    assert "Link the existing document" in message(code)


def test_vectorizing_reads_splits_and_stores(run, world):
    async def scenario(s):
        first = await vectorized(s, world, await upload(s))
        return first, await s.documents.vectorize("admin", [first[1].id])

    (queued, document), again = run(scenario)
    assert (queued, again) == (1, 0)
    assert (document.status, document.page_count, document.vector_model) == ("ready", 1, "fake-embed")
    assert world.vectors.count(document.id) >= 1


def test_a_scanned_file_fails_with_a_reason(run, world):
    async def scenario(s):
        document = await s.documents.upload("admin", "scan.pdf", blank_pdf())
        return (await vectorized(s, world, document))[1]

    document = run(scenario)
    assert (document.status, document.error_code) == ("failed", "no_text")


def test_an_unreachable_model_fails_and_can_be_retried(run, world):
    async def scenario(s):
        document = await upload(s)
        world.embedder.failure = "model_unreachable"
        failed = (await vectorized(s, world, document))[1]
        world.embedder.failure = None
        return failed, await vectorized(s, world, failed)

    failed, (queued, ready) = run(scenario)
    assert (failed.status, failed.error_code) == ("failed", "model_unreachable")
    assert queued == 1 and (ready.status, ready.error_code) == ("ready", "")


def test_a_changed_embedding_model_offers_ready_files_again(run, world):
    async def scenario(s):
        ready = (await vectorized(s, world, await upload(s)))[1]
        before = s.documents.needs_vectors(ready)
        world.embedder.model = "other"
        after = s.documents.needs_vectors(ready)
        return before, after, await vectorized(s, world, ready)

    before, after, (queued, document) = run(scenario)
    assert (before, after, queued, document.vector_model) == (False, True, 1, "other")


def test_deleting_during_the_job_leaves_nothing(run, world):
    async def scenario(s):
        document = await upload(s)
        embed = world.embedder.embed_documents

        async def delete_then_embed(texts):
            await s.documents.delete("admin", document.id)
            return await embed(texts)

        world.embedder.embed_documents = delete_then_embed
        await s.documents.vectorize("admin", [document.id])
        await s.run_job("vectorize", document.id)
        return document.id, await s.repository.find(Document)

    document_id, left = run(scenario)
    assert left == [] and world.vectors.count(document_id) == 0 and files(world) == []


def test_delete_removes_file_vectors_and_links(run, world):
    async def scenario(s):
        document = (await vectorized(s, world, await upload(s)))[1]
        await s.repository.add(DocumentRequirement(document_id=document.id, requirement_id="r" * 32))
        await s.documents.delete("admin", document.id)
        with pytest.raises(AppError) as missing:
            await s.documents.get(document.id)
        return document.id, missing.value.status_code, await s.repository.find(DocumentRequirement)

    document_id, status, links = run(scenario)
    assert status == 404 and links == []
    assert files(world) == [] and world.vectors.count(document_id) == 0


def test_documents_have_their_own_page_limit(run, world):
    """Study material is longer than a CV: MAX_PAGES does not apply, INTERVIEW_MAX_PAGES does."""
    assert (world.settings.max_pages, world.settings.interview_max_pages) == (20, 200)

    async def scenario(s):
        long = await s.documents.upload("admin", "book.pdf", pdf(*[f'<div style="page-break-after: always">{TEXT}</div>'] * 25))
        accepted = (await vectorized(s, world, long))[1]
        world.settings.interview_max_pages = 2
        short = await s.documents.upload("admin", "three.pdf", pdf(*[f'<div style="page-break-after: always">More {TEXT}</div>'] * 3))
        return accepted, (await vectorized(s, world, short))[1]

    accepted, refused = run(scenario)
    assert accepted.status == "ready" and accepted.page_count > 20
    assert (refused.status, refused.error_code) == ("failed", "too_many_pages")
