import pytest
from sqlalchemy import select

from app.modules.resume_builder.errors import Rejected
from tests.resume_builder.fakes import blank_pdf, pdf

PYTHON_CV = ("Asha Rao", "asha@example.com", "Built Python services at Acme Ltd", "SQL reporting")
JAVA_CV = ("Ben Ode", "ben@example.com", "Wrote Java applications at Globex", "SQL tuning")
NURSE_CV = ("Cara Lim", "cara@example.com", "Nursing at City Hospital")


def reply(schema: str, prompt: str) -> dict:
    if schema == "CandidateDetails":
        name = next((n for n in ("Asha Rao", "Ben Ode", "Cara Lim", "Dev Nair") if n in prompt), "")
        email = "asha@example.com" if "asha@example.com" in prompt else ""
        return {"name": name, "email": email}
    if schema == "Judgement":
        verdicts = []
        for index, (word, quote) in enumerate([("Python", "Python services"), ("SQL", "SQL")]):
            if word in prompt.split("RESUME")[-1]:
                if quote not in prompt:
                    quote = f"{word} scripts"
                verdicts.append({"criterion": index + 1, "verdict": "met", "quote": quote})
        return {"verdicts": verdicts}
    return {"headline": "", "summary": "", "skills": ["Python", "Rust"], "experience": [], "education": [],
            "certifications": []}


def requirement_form(**changes) -> dict:
    return {"title": "Backend developer", "description": "APIs", "must_have": "Python\n",
            "nice_to_have": "SQL", "min_years": ""} | changes


async def ingest(services, *lines, filename="cv.pdf"):
    resume = await services.resumes.upload("admin", filename, pdf(*lines))
    await services.run_job("ingest", resume.id)
    return await services.resumes.get(resume.id)


def test_upload_is_queued_then_indexed(run, world):
    world.model.reply = reply

    async def scenario(s):
        queued = await s.resumes.upload("admin", "../../evil name.pdf", pdf(*PYTHON_CV))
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
        await s.resumes.retry("admin", failed.id)
        await s.run_job("ingest", failed.id)
        return failed, await s.resumes.get(failed.id)

    failed, retried = run(scenario)
    assert failed.error_code == "model_unreachable" and retried.status == "ready" and retried.error_code == ""


def test_queue_outage_marks_the_upload_failed(run, world):
    world.queue.fail = True

    async def scenario(s):
        return await s.resumes.upload("admin", "a.pdf", pdf(*PYTHON_CV))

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


def test_matching_ranks_top_three_with_verified_evidence(run, world):
    world.model.reply = reply

    async def scenario(s):
        for lines in (NURSE_CV, JAVA_CV, PYTHON_CV, ("Dev Nair", "Python scripts", "no database work")):
            await ingest(s, *lines)
        requirement = await s.requirements.create("admin", requirement_form())
        started = await s.matches.start("admin", requirement.id)
        await s.run_job("match", started.id)
        return await s.matches.latest(requirement.id)

    result = run(scenario)
    assert result.status == "ready" and result.done == result.total == 4
    assert [(c.name, c.score) for c in result.top] == [("Asha Rao", 10), ("Dev Nair", 8), ("Ben Ode", 3)]
    assert len(result.ranked) == 4 and result.ranked[-1].score == 1
    assert result.top[0].verdicts[0].quote == "Python services"
    judged = [user for system, user in world.model.prompts if "RESUME" in user and "CRITERIA" in user]
    assert judged and not any("asha@example.com" in p or "Asha Rao" in p for p in judged)


def test_unverifiable_quote_counts_as_not_met(run, world):
    def lying(schema, prompt):
        if schema == "Judgement":
            return {"verdicts": [{"criterion": 1, "verdict": "met", "quote": "ten years leading Python teams"},
                                 {"criterion": 99, "verdict": "met", "quote": "Python"}]}
        return reply(schema, prompt)

    world.model.reply = lying

    async def scenario(s):
        await ingest(s, *PYTHON_CV)
        requirement = await s.requirements.create("admin", requirement_form())
        started = await s.matches.start("admin", requirement.id)
        await s.run_job("match", started.id)
        return await s.matches.latest(requirement.id)

    [candidate] = run(scenario).top
    assert candidate.score == 1 and [v.verdict for v in candidate.verdicts] == ["not_met", "not_met"]


def test_only_the_shortlist_is_assessed(run, world):
    world.model.reply = reply
    world.settings.shortlist_size = 1

    async def scenario(s):
        await ingest(s, *NURSE_CV)
        await ingest(s, *PYTHON_CV)
        requirement = await s.requirements.create("admin", requirement_form())
        started = await s.matches.start("admin", requirement.id)
        await s.run_job("match", started.id)
        return await s.matches.latest(requirement.id)

    result = run(scenario)
    assert [c.name for c in result.top] == ["Asha Rao"]
    assert [c.name for c in result.not_assessed] == ["Cara Lim"]


def test_match_needs_a_ready_resume_and_does_not_double_start(run, world):
    world.model.reply = reply

    async def scenario(s):
        requirement = await s.requirements.create("admin", requirement_form())
        with pytest.raises(Rejected) as error:
            await s.matches.start("admin", requirement.id)
        await ingest(s, *PYTHON_CV)
        first = await s.matches.start("admin", requirement.id)
        second = await s.matches.start("admin", requirement.id)
        return error.value.code, first.id == second.id

    assert run(scenario) == ("no_resumes", True)


def test_model_outage_fails_the_match_run(run, world):
    world.model.reply = reply

    async def scenario(s):
        await ingest(s, *PYTHON_CV)
        requirement = await s.requirements.create("admin", requirement_form())
        started = await s.matches.start("admin", requirement.id)
        world.model.failure = "model_unreachable"
        await s.run_job("match", started.id)
        return await s.matches.latest(requirement.id)

    result = run(scenario)
    assert (result.status, result.error_code, result.top) == ("failed", "model_unreachable", [])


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
        requirement = await s.requirements.create("admin", requirement_form())
        started = await s.matches.start("admin", requirement.id)
        await s.run_job("match", started.id)
        cv = await s.cvs.request("admin", requirement.id, resume.id)
        await s.resumes.delete("admin", resume.id)
        await s.run_job("cv", cv.id)  # a job arriving late must be harmless
        await s.run_job("ingest", resume.id)
        result = await s.matches.latest(requirement.id)
        return resume, result, await s.cvs.find(cv.id), await s.resumes.list()

    resume, result, cv, resumes = run(scenario)
    assert result.ranked == [] and cv is None and resumes == []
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
        numbers = [int(line.split(".")[0]) for line in prompt.split("\n\nRESUME")[0].splitlines()[1:]]
        return {"verdicts": [{"criterion": n, "verdict": "met", "quote": "Python services"} for n in numbers]}

    world.model.reply = every_one_met

    async def scenario(s):
        await ingest(s, *PYTHON_CV)
        requirement = await s.requirements.create(
            "admin", requirement_form(must_have="\n".join(f"skill {i}" for i in range(25)), nice_to_have=""))
        started = await s.matches.start("admin", requirement.id)
        await s.run_job("match", started.id)
        return await s.matches.latest(requirement.id)

    [candidate] = run(scenario).top
    assert candidate.score == 10 and [v.criterion for v in candidate.verdicts] == [f"skill {i}" for i in range(25)]
    judged = [user for _, user in world.model.prompts if user.startswith("CRITERIA")]
    assert len(judged) == 4 and all(len(p.split("\n\nRESUME")[0].splitlines()) <= 9 for p in judged)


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
