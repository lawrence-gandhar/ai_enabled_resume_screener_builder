"""Starting batches: who is included, what is queued, and the controls on a batch."""

from tests.resume_builder.fakes import pdf
from tests.resume_builder.replies import PYTHON_CV, reply
from tests.resume_builder.test_services import requirement_form

OTHER_CV = ("Ben Ode", "ben@example.com", "Wrote Java applications at Globex", "SQL tuning")


def batch_jobs(world):
    return [job for job in world.queue.jobs if job[0] in ("batch", "batch_retry")]


def test_start_analyze_skips_busy_and_already_read_cvs_and_creates_one_batch(run, world):
    world.model.reply = reply

    async def scenario(s):
        read = (await s.resumes.upload("admin", "a.pdf", pdf(*PYTHON_CV))).id
        await s.batches.start_analyze("admin", [read])
        await s.run_job(*batch_jobs(world)[-1])
        busy = (await s.resumes.upload("admin", "b.pdf", pdf(*OTHER_CV))).id
        await s.batches.start_analyze("admin", [busy])
        world.queue.jobs.clear()
        new = (await s.resumes.upload("admin", "c.pdf", pdf("Cara Lim", "cara@example.com", "SQL work"))).id
        count = await s.batches.start_analyze("admin", [read, busy, new, new, "0" * 32])
        batch = await s.batches.get(batch_jobs(world)[0][1])
        return count, batch_jobs(world), batch, new

    count, jobs, batch, new = run(scenario)
    assert count == 1 and len(jobs) == 1 and batch.resume_ids == [new] and batch.kind == "analyze"


def test_a_second_start_for_the_same_cvs_creates_no_second_batch(run, world):
    async def scenario(s):
        ids = [(await s.resumes.upload("admin", "a.pdf", pdf(*PYTHON_CV))).id]
        first = await s.batches.start_analyze("admin", ids)
        second = await s.batches.start_analyze("admin", ids)
        return first, second, len(batch_jobs(world))

    assert run(scenario) == (1, 0, 1)


def test_nothing_to_analyze_creates_no_batch(run, world):
    async def scenario(s):
        return await s.batches.start_analyze("admin", ["0" * 32]), await s.batches.current("analyze")

    assert run(scenario) == (0, None) and batch_jobs(world) == []


def test_start_rate_chooses_the_pairs_then_one_batch_rates_them(run, world):
    world.model.reply = reply

    async def scenario(s):
        ids = [(await s.resumes.upload("admin", f"{n}.pdf", pdf(*cv))).id for n, cv in enumerate((PYTHON_CV, OTHER_CV))]
        await s.batches.start_analyze("admin", ids)
        await s.run_job(*batch_jobs(world)[-1])
        requirement = await s.requirements.create("admin", requirement_form(must_have="Builds APIs\nPython"))
        world.queue.jobs.clear()
        accepted, queued = await s.batches.start_rate("admin", [(requirement.id, i) for i in ids])
        batch = await s.batches.current("rate")
        await s.run_job(*batch_jobs(world)[-1])
        return accepted, queued, batch, await s.batches.get(batch.id), len(batch_jobs(world))

    accepted, queued, before, after, jobs = run(scenario)
    assert (accepted, queued, jobs) == (2, 2, 1) and before.kind == "rate" and len(before.resume_ids) == 2
    assert (after.status, after.done) == ("completed", 2)


def test_a_queue_outage_fails_the_batch_and_the_cvs(run, world):
    async def scenario(s):
        resume = await s.resumes.upload("admin", "a.pdf", pdf(*PYTHON_CV))
        world.queue.fail = True
        count = await s.batches.start_analyze("admin", [resume.id])
        return count, await s.resumes.get(resume.id), await s.batches.current("analyze")

    count, resume, batch = run(scenario)
    assert count == 1 and (resume.status, resume.error_code) == ("failed", "queue_unavailable")
    assert batch.status == "failed"


def test_pause_resume_and_retry_do_nothing_for_an_unknown_batch(run, world):
    async def scenario(s):
        for call in (s.batches.pause, s.batches.resume, s.batches.retry_failed):
            await call("admin", "missing")
        return await s.audit.recent(10)

    assert run(scenario) == [] and batch_jobs(world) == []
