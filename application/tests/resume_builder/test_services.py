import pytest
from sqlalchemy import select

from app.modules.resume_builder.errors import Rejected
from tests.resume_builder.fakes import blank_pdf, pdf
from tests.resume_builder.replies import PYTHON_CV, numbered, reply

def requirement_form(**changes) -> dict:
    return {"title": "Backend developer", "description": "APIs", "must_have": "Python\n",
            "nice_to_have": "SQL", "min_years": ""} | changes


async def ingest(services, *lines, filename="cv.pdf"):
    resume = await services.resumes.upload("admin", filename, pdf(*lines))
    await services.resumes.analyze("admin", [resume.id])
    await services.run_job("ingest", resume.id)
    return await services.resumes.get(resume.id)


def test_upload_waits_for_analyze(run, world):
    async def scenario(s):
        resume = await s.resumes.upload("admin", "a.pdf", pdf(*PYTHON_CV))
        return resume.status, list(world.queue.jobs)

    assert run(scenario) == ("new", [])


def test_analyze_queues_only_cvs_that_need_it(run, world):
    world.model.reply = reply

    async def scenario(s):
        read = await ingest(s, *PYTHON_CV)
        busy = await s.resumes.upload("admin", "b.pdf", pdf("Ben Ode", "ben@example.com", "SQL work"))
        await s.resumes.analyze("admin", [busy.id])
        new = await s.resumes.upload("admin", "c.pdf", pdf("Cara Lim", "cara@example.com", "SQL work"))
        world.queue.jobs.clear()
        count = await s.resumes.analyze("admin", [read.id, busy.id, new.id, new.id, "0" * 32])
        return count, list(world.queue.jobs), new.id

    count, jobs, new_id = run(scenario)
    assert count == 1 and jobs == [("ingest", new_id)]


def test_upload_is_queued_then_indexed(run, world):
    world.model.reply = reply

    async def scenario(s):
        uploaded = await s.resumes.upload("admin", "../../evil name.pdf", pdf(*PYTHON_CV))
        await s.resumes.analyze("admin", [uploaded.id])
        queued = await s.resumes.get(uploaded.id)
        await s.run_job("ingest", queued.id)
        return queued, await s.resumes.get(queued.id)

    queued, done = run(scenario)
    assert queued.status == "queued" and world.queue.jobs == [("ingest", queued.id)]
    assert done.status == "ready" and done.candidate_name == "Asha Rao" and done.candidate_email == "asha@example.com"
    assert done.filename == "evil name.pdf" and world.vectors.count(done.id) >= 1


@pytest.mark.parametrize(("data", "code"), [
    (b"hello", "not_pdf"), (b"", "not_pdf"), (b"%PDF-" + b"0" * (11 * 1024 * 1024), "too_large")])
def test_bad_uploads_are_rejected(run, data, code):
    async def scenario(s):
        with pytest.raises(Rejected) as error:
            await s.resumes.upload("admin", "x.pdf", data)
        return error.value.code, await s.resumes.list()

    assert run(scenario) == (code, [])


def test_identical_file_is_rejected(run):
    data = pdf(*PYTHON_CV)

    async def scenario(s):
        await s.resumes.upload("admin", "a.pdf", data)
        with pytest.raises(Rejected) as error:
            await s.resumes.upload("admin", "b.pdf", data)
        return error.value.code

    assert run(scenario) == "duplicate"


@pytest.mark.parametrize(("data", "code"), [
    (blank_pdf(), "no_text"), (blank_pdf(21), "too_many_pages"), (b"%PDF-1.7 broken", "unreadable_pdf")])
def test_unusable_pdf_fails_with_a_reason(run, data, code):
    async def scenario(s):
        resume = await s.resumes.upload("admin", "a.pdf", data)
        await s.resumes.analyze("admin", [resume.id])
        await s.run_job("ingest", resume.id)
        return await s.resumes.get(resume.id)

    resume = run(scenario)
    assert (resume.status, resume.error_code) == ("failed", code)


def test_model_outage_fails_and_retry_succeeds(run, world):
    world.model.reply = reply
    world.embedder.failure = "model_unreachable"

    async def scenario(s):
        failed = await ingest(s, *PYTHON_CV)
        world.embedder.failure = None
        await s.resumes.analyze("admin", [failed.id])
        await s.run_job("ingest", failed.id)
        return failed, await s.resumes.get(failed.id)

    failed, retried = run(scenario)
    assert failed.error_code == "model_unreachable" and retried.status == "ready" and retried.error_code == ""


def test_queue_outage_marks_the_analysis_failed(run, world):
    world.queue.fail = True

    async def scenario(s):
        resume = await s.resumes.upload("admin", "a.pdf", pdf(*PYTHON_CV))
        await s.resumes.analyze("admin", [resume.id])
        return await s.resumes.get(resume.id)

    resume = run(scenario)
    assert (resume.status, resume.error_code) == ("failed", "queue_unavailable")


@pytest.mark.parametrize(("field", "value"), [
    ("title", " "), ("must_have", "\n  \n"), ("min_years", "ten"), ("min_years", "99")])
def test_requirement_validation(run, field, value):
    async def scenario(s):
        with pytest.raises(Rejected) as error:
            await s.requirements.create("admin", requirement_form(**{field: value}))
        return error.value.errors

    assert field in run(scenario)


async def work(s, world):
    while world.queue.jobs:
        kind, item = world.queue.jobs.pop(0)
        await s.run_job(kind, item)


async def results(s, world, **changes):
    requirement = await s.requirements.create("admin", requirement_form(**changes))
    await work(s, world)
    return requirement, await s.matches.view(requirement.id)


def test_everyone_is_listed_by_pass_score_with_evidence(run, world):
    world.model.reply = reply

    async def scenario(s):
        for number in range(12):
            await ingest(s, f"Person {number}", f"p{number}@example.com", "Nursing at City Hospital",
                         filename=f"{number}.pdf")
        await ingest(s, *PYTHON_CV)
        _, view = await results(s, world)
        return view

    view = run(scenario)
    assert len(view.meets) + len(view.below) == 13 and not view.polling and not view.unrated
    [asha] = view.meets
    assert (asha.score, asha.met, view.pass_score) == (10, 2, 7)
    assert [v.verdict for v in asha.verdicts] == ["met", "met"]


def test_changing_the_pass_score_moves_people_without_rating_again(run, world):
    world.model.reply = reply

    async def scenario(s):
        await ingest(s, "Ben Ode", "ben@example.com", "SQL tuning")
        requirement, before = await results(s, world)
        calls = len(world.model.prompts)
        await s.requirements.update("admin", requirement.id, requirement_form(pass_score="3"))
        return before, await s.matches.view(requirement.id), calls, list(world.queue.jobs)

    before, after, calls, jobs = run(scenario)
    assert [c.name for c in before.below] == ["Ben Ode"] and [c.name for c in after.meets] == ["Ben Ode"]
    assert jobs == [] and len(world.model.prompts) == calls


def test_the_highest_scoring_cv_is_recommended_the_newest_on_a_tie(run, world):
    world.model.reply = reply

    async def scenario(s):
        await ingest(s, "Asha Rao", "asha@example.com", "Python work", "SQL work", filename="both.pdf")
        await ingest(s, "Asha Rao", "asha@example.com", "Python work", filename="one.pdf")
        _, first = await results(s, world)
        await ingest(s, "Asha Rao", "asha@example.com", "Python work", "SQL daily", filename="newer.pdf")
        await work(s, world)
        return first, await s.matches.view((await s.requirements.list())[0].id)

    first, second = run(scenario)
    assert [(c.filename, c.recommended) for c in first.meets[0].cvs] == [("one.pdf", False), ("both.pdf", True)]
    assert [c.filename for c in second.meets[0].cvs if c.recommended] == ["newer.pdf"]


def test_missing_ratings_are_restored_by_rate_now(run, world):
    """As after the upgrade: people and requirements exist, ratings do not."""
    world.model.reply = reply

    async def scenario(s):
        resume = await ingest(s, *PYTHON_CV)
        requirement, _ = await results(s, world)
        await s.rating_store.delete_ratings(resume.person_id)
        empty = await s.matches.view(requirement.id)
        calls = len(world.model.prompts)
        await s.matches.rate("admin")
        await work(s, world)
        return empty, await s.matches.view(requirement.id), calls

    empty, restored, calls = run(scenario)
    assert empty.unrated and empty.meets == empty.below == []
    assert not restored.unrated and len(restored.meets) == 1 and len(world.model.prompts) == calls


def test_a_failed_rating_is_explained_and_can_be_run_again(run, world):
    world.model.reply = reply

    async def scenario(s):
        await ingest(s, *PYTHON_CV)
        world.model.failure = "model_unreachable"
        requirement, failed = await results(s, world, must_have="Builds APIs", nice_to_have="")
        world.model.failure = None
        await s.matches.rate("admin")
        waiting = await s.matches.view(requirement.id)
        await work(s, world)
        return failed, waiting, await s.matches.view(requirement.id)

    failed, waiting, done = run(scenario)
    assert failed.unrated and "cannot be reached" in failed.failure and failed.below[0].unchecked == 1
    assert waiting.polling and not waiting.unrated
    assert not done.unrated and done.failure == "" and done.below[0].unchecked == 0


def test_unverifiable_quote_counts_as_not_met(run, world):
    def lying(schema, prompt):
        if schema == "Judgement":
            return {"verdicts": [{"criterion": 1, "verdict": "met", "quote": "ten years leading teams"},
                                 {"criterion": 99, "verdict": "met", "quote": "Python"}]}
        return reply(schema, prompt)

    world.model.reply = lying

    async def scenario(s):
        await ingest(s, *PYTHON_CV)
        _, view = await results(s, world, must_have="Leads teams", nice_to_have="")
        return view

    [candidate] = run(scenario).below
    assert candidate.score == 1 and [v.verdict for v in candidate.verdicts] == ["not_met"]


def test_cv_is_generated_grounded_and_downloadable(run, world):
    world.model.reply = reply

    async def scenario(s):
        resume = await ingest(s, *PYTHON_CV)
        requirement = await s.requirements.create("admin", requirement_form())
        queued = await s.cvs.request("admin", requirement.id, resume.id)
        await s.run_job("cv", queued.id)
        done = await s.cvs.get(queued.id)
        return done, await s.cvs.pdf("admin", done.id)

    done, (filename, data) = run(scenario)
    assert done.status == "ready" and done.content.skills == ["Python"] and "Rust" in " ".join(done.removed)
    assert filename.endswith(".pdf") and data.startswith(b"%PDF")


def test_deleting_a_resume_removes_everything_about_it(run, world):
    world.model.reply = reply

    async def scenario(s):
        resume = await ingest(s, *PYTHON_CV)
        requirement, _ = await results(s, world)
        cv = await s.cvs.request("admin", requirement.id, resume.id)
        await s.resumes.delete("admin", resume.id)
        await work(s, world)  # jobs arriving late must be harmless
        await s.run_job("ingest", resume.id)
        view = await s.matches.view(requirement.id)
        return resume, view, await s.cvs.find(cv.id), await s.resumes.list()

    resume, view, cv, resumes = run(scenario)
    assert view.meets == view.below == [] and cv is None and resumes == []
    assert world.vectors.count(resume.id) == 0 and not list(world.settings.files_path.glob("*"))


def test_audit_records_actions_without_resume_text(run, world):
    world.model.reply = reply

    async def scenario(s):
        resume = await ingest(s, *PYTHON_CV)
        await s.resumes.delete("admin", resume.id)
        return await s.audit.recent(20)

    events = run(scenario)
    assert {e.action for e in events} >= {"resume.upload", "resume.delete"}
    assert "Python services" not in str([(e.target, e.detail) for e in events])


def test_requirement_lists_and_description_have_no_size_limit(run):
    long_line = "Experience with " + "distributed systems " * 40
    data = requirement_form(description="d" * 20_000, must_have="\n".join(f"skill {i}" for i in range(60)),
                            nice_to_have=long_line)

    async def scenario(s):
        saved = await s.requirements.create("admin", data)
        return await s.requirements.get(saved.id)

    saved = run(scenario)
    assert len(saved.must_have) == 60 and saved.nice_to_have == [long_line.strip()] and len(saved.description) == 20_000


def test_many_criteria_are_judged_in_groups_and_all_scored(run, world):
    def every_one_met(schema, prompt):
        if schema != "Judgement":
            return reply(schema, prompt)
        return {"verdicts": [{"criterion": n, "verdict": "met", "quote": "Python"} for n, _ in numbered(prompt)]}

    world.model.reply = every_one_met

    async def scenario(s):
        await ingest(s, *PYTHON_CV)
        _, view = await results(
            s, world, must_have="\n".join(f"skill {i}" for i in range(25)), nice_to_have="")
        return view

    [candidate] = run(scenario).meets
    assert candidate.score == 10 and [v.criterion for v in candidate.verdicts] == [f"skill {i}" for i in range(25)]
    judged = [user for _, user in world.model.prompts if user.startswith("CRITERIA")]
    assert [len(numbered(p)) for p in judged] == [8, 8, 8, 1]


def test_a_very_long_requirement_still_leaves_room_for_the_resume(run, world):
    world.model.reply = reply

    async def scenario(s):
        resume = await ingest(s, *PYTHON_CV)
        requirement = await s.requirements.create("admin", requirement_form(description="d" * 100_000))
        queued = await s.cvs.request("admin", requirement.id, resume.id)
        await s.run_job("cv", queued.id)

    run(scenario)
    prompt = world.model.prompts[-1][1]
    assert len(prompt) < world.settings.ollama_context_size * 3 and "Built Python services" in prompt
    assert "Python" in prompt.split("RESUME")[0]  # skills come before the long description


def test_a_read_cv_is_not_read_again(run, world):
    world.model.reply = reply

    async def scenario(s):
        done = await ingest(s, *PYTHON_CV)
        calls = len(world.model.prompts)
        queued = await s.resumes.analyze("admin", [done.id])
        await s.run_job("ingest", done.id)  # a second delivery of the same job
        return queued, calls, await s.resumes.get(done.id)

    queued, calls, after = run(scenario)
    assert queued == 0 and len(world.model.prompts) == calls and after.status == "ready"
