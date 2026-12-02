"""Parallel analysis through the batch graph, with a fake model and an in-memory saver."""

import asyncio

import pytest
from ai_kit.llm.base import ModelError

from tests.resume_builder.fakes import pdf
from tests.resume_builder.replies import NAMES, reply

CVS = [("Asha Rao", "asha@example.com", "Python services"), ("Ben Ode", "ben@example.com", "Java work"),
       ("Cara Lim", "cara@example.com", "Nursing care"), ("Dev Nair", "dev@example.com", "SQL reports")]


@pytest.fixture(autouse=True)
def quick_retries(monkeypatch):
    real = asyncio.sleep

    async def quick(seconds, *args):
        await real(0)

    monkeypatch.setattr(asyncio, "sleep", quick)


async def upload_all(s, count=4):
    return [(await s.resumes.upload("admin", f"{n}.pdf", pdf(*CVS[n]))).id for n in range(count)]


async def run_batch(s, world, ids):
    await s.batches.start_analyze("admin", ids)
    [(kind, batch_id)] = [job for job in world.queue.jobs if job[0] == "batch"][-1:]
    await s.run_job(kind, batch_id)
    return await s.batches.get(batch_id)


def test_one_cv_makes_one_worker_and_four_make_four(run, world):
    world.model.reply = reply

    async def scenario(s):
        one = await run_batch(s, world, (await upload_all(s, 1)))
        world.model.prompts.clear()
        more = [(await s.resumes.upload("admin", f"x{n}.pdf", pdf(*CVS[n]))).id for n in (1, 2, 3)]
        four = await run_batch(s, world, more)
        return one, four, len([p for p in world.model.prompts if "RESUME" in p[1]])

    one, four, asked = run(scenario)
    assert (one.status, one.done) == ("completed", 1) and (four.status, four.done) == ("completed", 3)
    assert asked == 3


def test_each_worker_gets_only_its_own_cv(run, world):
    world.model.reply = reply

    async def scenario(s):
        await run_batch(s, world, await upload_all(s))
        return [p[1] for p in world.model.prompts if "RESUME" in p[1]]

    prompts = run(scenario)
    assert len(prompts) == 4
    assert all(sum(name in prompt for name in NAMES) == 1 for prompt in prompts)


def test_results_are_collected_without_overwriting_and_every_cv_is_read(run, world):
    world.model.reply = reply

    async def scenario(s):
        ids = await upload_all(s)
        batch = await run_batch(s, world, ids)
        return batch, [await s.resumes.get(i) for i in ids]

    batch, resumes = run(scenario)
    assert (batch.status, batch.done, batch.failed, batch.finished_at is not None) == ("completed", 4, 0, True)
    assert sorted(r.candidate_name for r in resumes) == sorted(c[0] for c in CVS)
    assert all(r.is_read and r.person_id for r in resumes)


def test_one_failing_cv_leaves_the_others_done_and_the_batch_partial(run, world):
    def brain(schema, prompt):
        if "Ben Ode" in prompt:
            raise ModelError("model_unauthorized")
        return reply(schema, prompt)

    world.model.reply = brain

    async def scenario(s):
        ids = await upload_all(s)
        batch = await run_batch(s, world, ids)
        return batch, [await s.resumes.get(i) for i in ids]

    batch, resumes = run(scenario)
    assert (batch.status, batch.done, batch.failed) == ("partial", 3, 1)
    failed = [r for r in resumes if r.status == "failed"]
    assert len(failed) == 1 and failed[0].error_code == "model_unauthorized"
    assert sum(r.is_read for r in resumes) == 3


def test_a_transient_model_error_is_retried_then_succeeds(run, world):
    tries = {"n": 0}

    def brain(schema, prompt):
        if schema == "Extraction" and "Asha Rao" in prompt:
            tries["n"] += 1
            if tries["n"] < 3:
                raise ModelError("model_timeout")
        return reply(schema, prompt)

    world.model.reply = brain

    async def scenario(s):
        return await run_batch(s, world, await upload_all(s, 1))

    batch = run(scenario)
    assert (batch.status, batch.done) == ("completed", 1) and tries["n"] == 3


def test_a_cv_deleted_during_the_batch_is_skipped(run, world):
    world.model.reply = reply

    async def scenario(s):
        ids = await upload_all(s, 2)
        await s.batches.start_analyze("admin", ids)
        await s.resumes.delete("admin", ids[0])
        [(kind, batch_id)] = [job for job in world.queue.jobs if job[0] == "batch"]
        await s.run_job(kind, batch_id)
        return await s.batches.get(batch_id)

    batch = run(scenario)
    assert (batch.status, batch.done, batch.failed) == ("completed", 1, 0)


def test_an_unconfigured_gateway_fails_every_cv_and_the_batch(run, world):
    world.model.failure = "model_not_configured"

    async def scenario(s):
        ids = await upload_all(s, 3)
        batch = await run_batch(s, world, ids)
        return batch, [await s.resumes.get(i) for i in ids]

    batch, resumes = run(scenario)
    assert (batch.status, batch.done, batch.failed) == ("failed", 0, 3)
    assert {(r.status, r.error_code) for r in resumes} == {("failed", "model_not_configured")}


def test_retry_failed_does_not_read_finished_cvs_again(run, world):
    broken = {"on": True}

    def brain(schema, prompt):
        if broken["on"] and "Ben Ode" in prompt:
            raise ModelError("model_unauthorized")
        return reply(schema, prompt)

    world.model.reply = brain

    async def scenario(s):
        ids = await upload_all(s, 2)
        batch = await run_batch(s, world, ids)
        before = len([p for p in world.model.prompts if "Asha Rao" in p[1]])
        broken["on"] = False
        await s.batches.retry_failed("admin", batch.id)
        await s.run_job("batch_retry", batch.id)
        after = len([p for p in world.model.prompts if "Asha Rao" in p[1]])
        return before, after, await s.batches.get(batch.id)

    before, after, batch = run(scenario)
    assert before == after and (batch.status, batch.done, batch.failed) == ("completed", 2, 0)


def test_the_steps_are_idempotent(run, world):
    world.model.reply = reply

    async def scenario(s):
        [resume_id] = await upload_all(s, 1)
        for _ in range(2):
            for step in ("begin", "read_pdf", "extract", "embed", "resolve_profile"):
                await getattr(s.ingest, step)(resume_id)
        return await s.resumes.get(resume_id)

    resume = run(scenario)
    assert resume.is_read and world.embedder.calls == 1
    assert len([p for p in world.model.prompts if "RESUME" in p[1]]) == 1


def test_pause_stops_the_batch_and_resume_finishes_it(run, world):
    world.model.reply = reply

    async def scenario(s):
        ids = await upload_all(s, 3)
        await s.batches.start_analyze("admin", ids)
        [(kind, batch_id)] = world.queue.jobs[-1:]
        await s.batches.pause("admin", batch_id)
        await s.run_job(kind, batch_id)
        stopped = await s.batches.get(batch_id)
        read_while_paused = len(world.model.prompts)
        await s.batches.resume("admin", batch_id)
        await s.run_job(*world.queue.jobs[-1])
        return stopped, read_while_paused, await s.batches.get(batch_id), await s.audit.recent(30)

    stopped, read_while_paused, finished, events = run(scenario)
    assert (stopped.status, read_while_paused) == ("paused", 0)
    assert (finished.status, finished.done, finished.paused) == ("completed", 3, False)
    assert {"batch.pause", "batch.resume"} <= {e.action for e in events}


def test_counts_move_while_the_batch_runs(run, world):
    world.model.reply = reply
    seen = []

    async def scenario(s):
        ids = await upload_all(s, 4)
        await s.batches.start_analyze("admin", ids)
        [(kind, batch_id)] = world.queue.jobs[-1:]
        real = world.embedder.embed_documents

        async def watching(texts):
            seen.append((await s.batches.get(batch_id)).done)  # read while the batch is still running
            return await real(texts)

        world.embedder.embed_documents = watching
        await s.run_job(kind, batch_id)
        return await s.batches.get(batch_id)

    batch = run(scenario)
    assert (batch.done, batch.failed) == (4, 0)
    assert len(seen) == 4 and max(seen) >= 1 and seen[0] == 0


def test_a_second_retry_request_queues_no_second_job(run, world):
    broken = {"on": True}

    def brain(schema, prompt):
        if broken["on"]:
            raise ModelError("model_unauthorized")
        return reply(schema, prompt)

    world.model.reply = brain

    async def scenario(s):
        ids = await upload_all(s, 2)
        batch = await run_batch(s, world, ids)
        world.queue.jobs.clear()
        broken["on"] = False
        await s.batches.retry_failed("admin", batch.id)
        await s.batches.retry_failed("admin", batch.id)
        return list(world.queue.jobs), (await s.batches.get(batch.id)).status

    jobs, status = run(scenario)
    assert jobs == [("batch_retry", jobs[0][1])] and status == "pending"


def test_retry_failed_on_a_rating_batch_rates_the_failed_pairs_again(run, world):
    from tests.resume_builder.test_ratings import Brain, require
    brain = Brain()
    world.model.reply = brain

    async def scenario(s):
        brain.cvs["alpha"] = {"name": "Asha Rao", "email": "asha@example.com", "skills": [],
                              "experience": [{"title": "Engineer", "employer": "Acme",
                                              "highlights": ["Built payment APIs"]}]}
        resume = await s.resumes.upload("admin", "alpha.pdf", pdf("Asha Rao", "asha@example.com", "Engineer", "Acme",
                                                                   "Built payment APIs", "alpha"))
        await s.batches.start_analyze("admin", [resume.id])
        await s.run_job(*world.queue.jobs[-1])
        requirement = await require(s, "Builds APIs")
        world.model.failure = "model_unauthorized"
        await s.batches.start_rate("admin", [(requirement.id, resume.id)])
        await s.run_job(*world.queue.jobs[-1])
        failed = [(p.status, p.error_code) for p in await s.rating_store.pairs()]
        world.model.failure = None
        batch = await s.batches.current("rate")
        await s.batches.retry_failed("admin", batch.id)
        await s.run_job(*world.queue.jobs[-1])
        return failed, [(p.status, p.error_code) for p in await s.rating_store.pairs()], await s.batches.get(batch.id), {
            r.resume_id: r.score for r in await s.rating_store.ratings(requirement.id)}

    failed, after, batch, scores = run(scenario)
    assert failed == [("failed", "model_unauthorized")]
    assert after == [("ready", "")] and (batch.status, batch.done, batch.failed) == ("completed", 1, 0)
    assert scores and all(score >= 1 for score in scores.values())


def test_a_rating_batch_tells_what_the_substep_is_doing(run, world, monkeypatch):
    from app.modules.resume_builder.batches.repository import BatchRepository
    from tests.resume_builder.test_ratings import Brain, require

    told = []
    real = BatchRepository.detail

    async def recording(self, batch_id, resume_id, text):
        told.append((batch_id, resume_id, text))
        await real(self, batch_id, resume_id, text)

    monkeypatch.setattr(BatchRepository, "detail", recording)
    brain = Brain()
    world.model.reply = brain

    async def scenario(s):
        brain.cvs["alpha"] = {"name": "Asha Rao", "email": "asha@example.com", "skills": [],
                              "experience": [{"title": "Engineer", "employer": "Acme",
                                              "highlights": ["Built payment APIs"]}]}
        resume = await s.resumes.upload("admin", "alpha.pdf", pdf("Asha Rao", "asha@example.com", "Engineer", "Acme",
                                                                   "Built payment APIs", "alpha"))
        await s.batches.start_analyze("admin", [resume.id])
        await s.run_job(*world.queue.jobs[-1])
        requirement = await require(s, "Builds APIs")
        await s.batches.start_rate("admin", [(requirement.id, resume.id)])
        await s.run_job(*world.queue.jobs[-1])
        return resume.id, await s.batches.current("rate")

    resume_id, batch = run(scenario)
    assert (batch.id, resume_id, "judging part 1 of 1") in told
