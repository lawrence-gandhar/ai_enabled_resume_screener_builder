import asyncio
import re

from litestar.stores.memory import MemoryStore
from litestar.testing import TestClient
import pytest
from service_kit.auth.limiter import MemoryLoginLimiter
from service_kit.db import Base
from sqlalchemy import create_engine

from app.main import create_app
from app.modules.resume_builder.container import build_services
from app.modules.resume_builder.models import Resume
from tests.resume_builder.fakes import pdf
from tests.resume_builder.replies import PYTHON_CV, reply
from tests.resume_builder.test_services import requirement_form

HTMX = {"HX-Request": "true"}


@pytest.fixture
def app_client(world):
    Base.metadata.create_all(create_engine(world.settings.database_url.get_secret_value().replace("+aiosqlite", "")))

    async def ok() -> None:
        return None

    app = create_app(world.settings, stores={"sessions": MemoryStore()}, limiter=MemoryLoginLimiter(),
                     health_checks={"database": ok, "redis": ok}, queue=world.queue, embedder=world.embedder,
                     model=world.model, vectors=world.vectors, model_status=world.model, saver=world.saving)
    world.model.reply = reply
    with TestClient(app) as client:
        client.get("/login")
        client.post("/login", data={"username": "admin", "password": "correct-horse-battery",
                                    "_csrf_token": client.cookies.get("app_csrftoken")})
        yield client


def headers(client):
    return HTMX | {"x-csrftoken": client.cookies.get("app_csrftoken")}


def post(client, path, data=None, files=None):
    return client.post(path, data=data or {}, files=files, headers=headers(client), follow_redirects=False)


def work(client, world):
    """Run every queued job, as the worker would."""
    state = client.app.state
    while world.queue.jobs:
        kind, item = world.queue.jobs.pop(0)
        with client.portal() as portal:
            portal.call(state.resume_builder.run_job, kind, item)


def kinds(world):
    return [kind for kind, _ in world.queue.jobs]


def batch_resumes(client, world):
    """The CVs of each queued batch, in the order queued."""
    batches = client.app.state.resume_builder.batches
    with client.portal() as portal:
        return [portal.call(batches.get, batch_id).resume_ids for _, batch_id in world.queue.jobs]


def upload(client, *files):
    return post(client, "/people", files=[("files", (name, data, "application/pdf")) for name, data in files])


def stored(client, call, *args):
    with client.portal() as portal:
        return portal.call(call, *args)


def found(client, filename):
    resumes = stored(client, client.app.state.resume_builder.resumes.list)
    return next(r for r in resumes if r.filename == filename)


def ready_resume(client, world, *lines, filename="asha.pdf"):
    upload(client, (filename, pdf(*(lines or PYTHON_CV))))
    resume = found(client, filename)
    post(client, "/people/analyze", {"ids": resume.id})
    work(client, world)
    return found(client, filename)


def rate(client, world, requirement_id, *resume_ids):
    """Tick CVs on a requirement and press Rate selected; every analyzed CV when none are given."""
    resumes = stored(client, client.app.state.resume_builder.resumes.list)
    ids = resume_ids or tuple(r.id for r in resumes if r.is_read)
    response = post_ids(client, f"/requirements/{requirement_id}/rate", *ids)
    work(client, world)
    return response


def post_ids(client, path, *ids):
    return client.post(path, content="&".join(f"ids={value}" for value in ids), follow_redirects=False,
                       headers=headers(client) | {"content-type": "application/x-www-form-urlencoded"})


def new_requirement(client) -> str:
    response = post(client, "/requirements", requirement_form())
    assert response.headers["hx-redirect"].startswith("/requirements")
    return re.search(r"/requirements/([0-9a-f]{32})/matches", client.get("/requirements").text).group(1)


@pytest.mark.parametrize("path", ["/", "/people", "/people/table", "/people/x", "/people/x/files/y",
                                  "/requirements", "/audit"])
def test_pages_need_a_login(app_client, path):
    app_client.cookies.clear()
    assert app_client.get(path, follow_redirects=False).status_code == 303


def test_menu_and_cookies_belong_to_this_service(app_client):
    page = app_client.get("/").text
    for label in ("Dashboard", "People", "Requirements", "Audit log", "Resume Builder"):
        assert label in page
    assert "app_session" in app_client.cookies and "AI gateway" in page


def test_dashboard_reports_a_model_problem_but_health_stays_ok(app_client, world):
    world.model.failure = "model_not_configured"
    assert "in Settings" in app_client.get("/").text and "LLM_URL" not in app_client.get("/").text
    assert app_client.get("/health").status_code == 200


def test_uploads_are_listed_as_not_analyzed(app_client, world):
    one = upload(app_client, ("asha.pdf", pdf(*PYTHON_CV)))
    assert one.status_code == 200 and "asha.pdf" in one.text
    two = upload(app_client, ("a.pdf", pdf("Second resume text here, enough")), ("notes.txt", b"hello"))
    assert "a.pdf" in two.text and "notes.txt: This is not a PDF file." in two.text
    page = app_client.get("/people").text
    for shown in ("CVs not analyzed", "asha.pdf", "Analyze selected", "Analyze all"):
        assert shown in page
    assert "every 3s" not in page and world.queue.jobs == []


def test_analyze_selected_and_all(app_client, world):
    upload(app_client, ("a.pdf", pdf("First resume text here, enough")),
           ("b.pdf", pdf("Second resume text here, enough")))
    first = found(app_client, "a.pdf")
    started = post(app_client, "/people/analyze", {"ids": first.id}).text
    assert kinds(world) == ["batch"] and "every 3s" in started
    post(app_client, "/people/analyze", {"all": "1"})
    assert kinds(world) == ["batch", "batch"]  # a second batch for the other CV only
    assert batch_resumes(app_client, world) == [[first.id], [found(app_client, "b.pdf").id]]


def test_analyze_with_nothing_chosen_or_gone(app_client, world):
    upload(app_client, ("a.pdf", pdf("First resume text here, enough")))
    assert "Tick at least one CV." in post(app_client, "/people/analyze").text and world.queue.jobs == []
    assert "Nothing to analyze" in post(app_client, "/people/analyze", {"ids": "0" * 32}).text
    real = found(app_client, "a.pdf").id
    app_client.post("/people/analyze", content=f"ids={'0' * 32}&ids={real}",
                    headers=headers(app_client) | {"content-type": "application/x-www-form-urlencoded"})
    assert kinds(world) == ["batch"] and batch_resumes(app_client, world) == [[real]]


def test_analyze_needs_csrf_and_a_login(app_client):
    assert app_client.post("/people/analyze", headers=HTMX).status_code == 403
    app_client.cookies.clear()
    assert app_client.post("/people/analyze", follow_redirects=False).status_code in (303, 403)


def test_upload_with_nothing_chosen_and_too_many(app_client):
    assert "Choose at least one PDF" in post(app_client, "/people", {"x": "1"}, files=[("other", ("a", b"", "text/plain"))]).text
    many = upload(app_client, *[(f"{i}.pdf", b"x") for i in range(21)])
    assert "at most 20" in many.text


def test_upload_needs_csrf(app_client):
    response = app_client.post("/people", files=[("files", ("a.pdf", b"%PDF-", "application/pdf"))], headers=HTMX)
    assert response.status_code == 403


def test_a_finished_upload_becomes_a_person_with_a_profile(app_client, world):
    world.model.reply = lambda schema, prompt: {
        "name": "Asha Rao", "email": "asha@example.com", "skills": [{"name": "Python"}, {"name": "Rust"}],
        "experience": [{"title": "Built Python services", "employer": "Acme Ltd"}]}
    resume = ready_resume(app_client, world)
    people = app_client.get("/people").text
    assert "Asha Rao" in people and "asha@example.com" in people and "every 3s" not in people
    page = app_client.get(f"/people/{resume.person_id}").text
    for shown in ("Python", "Acme Ltd", "asha.pdf", "Skill: Rust"):
        assert shown in page
    link = f"/people/{resume.person_id}/files/{resume.id}"
    assert f'href="{link}"' in page
    download = app_client.get(link)
    assert download.content.startswith(b"%PDF") and "attachment" in download.headers["content-disposition"]


def test_a_file_is_only_downloaded_through_its_own_person(app_client, world):
    first = ready_resume(app_client, world)
    second = ready_resume(app_client, world, "Ben Ode", "ben@example.com", "SQL tuning at Globex", filename="ben.pdf")
    assert app_client.get(f"/people/{first.person_id}/files/{second.id}").status_code == 404


def test_people_are_found_by_name_email_or_skill(app_client, world):
    ready_resume(app_client, world)
    ready_resume(app_client, world, "Ben Ode", "ben@example.com", "Java at Globex", filename="ben.pdf")
    for query in ("asha", "asha@example", "python"):
        found = app_client.get(f"/people/table?q={query}", headers=HTMX).text
        assert "Asha Rao" in found and "Ben Ode" not in found
    assert "No people match" in app_client.get("/people/table?q=cobol", headers=HTMX).text


def test_a_cv_without_an_email_is_flagged_and_markup_is_escaped(app_client, world):
    world.model.reply = lambda schema, prompt: {"name": "<script>x</script>", "skills": [{"name": "Python"}]}
    resume = ready_resume(app_client, world, "<script>x</script>".replace("<", "&lt;"), "Python work for a year")
    for path in ("/people", f"/people/{resume.person_id}"):
        page = app_client.get(path).text
        assert "<script>x" not in page and "&lt;script&gt;x" in page and "No email" in page


def test_a_failed_upload_is_listed_and_can_be_deleted(app_client, world):
    world.model.reply = lambda schema, prompt: {}
    resume = ready_resume(app_client, world)
    page = app_client.get("/people").text
    assert "asha.pdf" in page and "No details could be read" in page and "No people yet" in page
    after = post(app_client, f"/people/files/{resume.id}/delete").text
    assert "asha.pdf deleted." in after and "No details could be read" not in after


def unread(client, resume):
    """As a CV migrated from the first version: ready, but its details were never read."""
    stored(client, lambda: client.app.state.resume_builder.repository.change(Resume, resume.id, extracted=None))


def test_an_analyzed_cv_offers_no_second_analysis(app_client, world):
    resume = ready_resume(app_client, world)
    page = app_client.get(f"/people/{resume.person_id}").text
    assert 'title="Analyze"' not in page and "Analyzed" in page
    assert "Nothing to analyze" in post(app_client, "/people/analyze", {"ids": resume.id}).text
    assert world.queue.jobs == []


def test_analyzing_a_failed_cv_and_deleting_from_the_person_page(app_client, world):
    resume = ready_resume(app_client, world)
    back = f"/people/{resume.person_id}"
    unread(app_client, resume)
    assert 'title="Analyze"' in app_client.get(back).text
    again = post(app_client, "/people/analyze", {"ids": resume.id, "back": resume.person_id})
    assert again.headers["hx-redirect"] == f"{back}?notice=reading" and "every 3s" in app_client.get(back).text
    work(app_client, world)
    gone = post(app_client, f"{back}/delete")
    assert gone.headers["hx-redirect"] == "/people?notice=person_deleted"
    assert app_client.get(back).status_code == 404
    assert "No people yet" in app_client.get("/people?notice=person_deleted").text


@pytest.mark.parametrize("path", ["/people/{x}/delete", "/people/files/{x}/delete"])
def test_changes_need_csrf_and_a_known_id(app_client, path):
    url = path.format(x="0" * 32)
    assert app_client.post(url, headers=HTMX).status_code == 403
    assert post(app_client, url).status_code == 404


def test_requirement_form_validation_and_edit(app_client):
    panel = app_client.get("/requirements/new", headers=HTMX).text
    for name in ("title", "description", "must_have", "nice_to_have", "min_years"):
        assert f'name="{name}"' in panel
    bad = post(app_client, "/requirements", requirement_form(title=""))
    assert "Enter a title" in bad.text and "Python" in bad.text
    requirement_id = new_requirement(app_client)
    assert "Backend developer" in app_client.get(f"/requirements/{requirement_id}/edit", headers=HTMX).text


def test_results_without_choices_say_what_to_do(app_client):
    requirement_id = new_requirement(app_client)
    page = app_client.get(f"/requirements/{requirement_id}/matches").text
    assert "No one rated yet" in page and "No analyzed CVs to choose" in page and "Rate now" not in page


def test_matches_offer_cvs_to_choose_without_scores(app_client, world):
    ready_resume(app_client, world)
    requirement_id = new_requirement(app_client)
    page = app_client.get(f"/requirements/{requirement_id}/matches").text
    for shown in ("Choose CVs", "Rate selected", "asha.pdf", badge("Python", "success"),
                  f'hx-post="/requirements/{requirement_id}/rate"'):
        assert shown in page
    assert "/ 10" not in page and world.queue.jobs == []


def test_choosing_list_is_outside_the_polled_region(app_client, world):
    ready_resume(app_client, world)
    requirement_id = new_requirement(app_client)
    page = app_client.get(f"/requirements/{requirement_id}/matches").text
    assert page.index('id="choose-cvs"') < page.index('id="results-region"')
    assert "choose-cvs" not in app_client.get(f"/requirements/{requirement_id}/results", headers=HTMX).text


def test_rate_selected_then_remove(app_client, world):
    resume = ready_resume(app_client, world)
    other = ready_resume(app_client, world, "Ben Ode", "ben@example.com", "SQL tuning", filename="ben.pdf")
    requirement_id = new_requirement(app_client)
    started = rate(app_client, world, requirement_id, resume.id)
    assert started.headers["hx-redirect"] == f"/requirements/{requirement_id}/matches?notice=rating"
    url = f"/requirements/{requirement_id}/results"
    results = app_client.get(url, headers=HTMX).text
    for shown in ("Meets requirement (1)", "Asha Rao", "Combined", "10", "asha.pdf", "Recommended",
                  f'href="/people/{resume.person_id}"', f'href="/people/{resume.person_id}/files/{resume.id}"',
                  f'hx-post="/requirements/{requirement_id}/cv/{resume.id}"',
                  f'hx-post="/requirements/{requirement_id}/remove/{resume.id}"'):
        assert shown in results
    assert "ben.pdf" not in results and "every 5s" not in results
    page = app_client.get(f"/requirements/{requirement_id}/matches").text
    assert f'value="{other.id}"' in page and f'value="{resume.id}"' not in page and "person" in page
    remove = f"/requirements/{requirement_id}/remove/{resume.id}"
    assert app_client.post(remove, headers=HTMX).status_code == 403
    assert app_client.post(f"/requirements/{requirement_id}/rate", headers=HTMX).status_code == 403
    assert "No one rated yet" in post(app_client, remove).text


def test_rate_with_nothing_ticked_or_nothing_to_rate(app_client, world):
    requirement_id = new_requirement(app_client)
    url = f"/requirements/{requirement_id}/rate"
    nothing = post(app_client, url)
    assert "Tick at least one CV." in nothing.text and nothing.headers["hx-reswap"] == "none"
    assert "Nothing to rate" in post_ids(app_client, url, "0" * 32).text and world.queue.jobs == []


def test_results_poll_while_rating_and_offer_rate_again_after_a_failure(app_client, world):
    resume = ready_resume(app_client, world)
    post(app_client, "/requirements", requirement_form(must_have="Builds APIs"))
    requirement_id = re.search(r"/requirements/([0-9a-f]{32})/matches", app_client.get("/requirements").text).group(1)
    url = f"/requirements/{requirement_id}/results"
    post_ids(app_client, f"/requirements/{requirement_id}/rate", resume.id)
    waiting = app_client.get(url, headers=HTMX).text
    assert "every 5s" in waiting and "Not checked" in waiting and "provisional" in waiting
    assert "Rate again" not in waiting
    world.model.failure = "model_unreachable"
    work(app_client, world)
    failed = app_client.get(url, headers=HTMX).text
    assert "Rate again" in failed and "cannot be reached" in failed and "every 5s" not in failed
    world.model.failure = None
    rate(app_client, world, requirement_id, resume.id)
    assert "Rate again" not in app_client.get(url, headers=HTMX).text


def test_a_poll_with_nothing_new_leaves_the_results_alone(app_client, world):
    resume = ready_resume(app_client, world)
    post(app_client, "/requirements", requirement_form(must_have="Builds APIs"))
    requirement_id = re.search(r"/requirements/([0-9a-f]{32})/matches", app_client.get("/requirements").text).group(1)
    post_ids(app_client, f"/requirements/{requirement_id}/rate", resume.id)
    shown = app_client.get(f"/requirements/{requirement_id}/matches").text
    poll = re.search(r'hx-get="(/requirements/[0-9a-f]{32}/results\?seen=[0-9a-f]+[^"]*)"', shown).group(1).replace("&amp;", "&")
    quiet = app_client.get(poll, headers=HTMX)
    assert quiet.status_code == 204 and quiet.content == b""
    work(app_client, world)
    changed = app_client.get(poll, headers=HTMX)
    assert changed.status_code == 200 and "every 5s" not in changed.text


def badge(label: str, tone: str = "neutral") -> str:
    return f'<span class="ui-badge ui-badge--{tone}">{label}</span>'


def rust_role(client) -> str:
    post(client, "/requirements", requirement_form(title="Rust role", must_have="Rust", nice_to_have=""))
    found = stored(client, client.app.state.resume_builder.requirements.list)
    return next(r.id for r in found if r.title == "Rust role")


def test_people_list_shows_skills_and_fitting_requirements_as_badges(app_client, world):
    ready_resume(app_client, world)
    page = app_client.get("/people").text
    assert badge("Python") in page and "Not rated yet" in page
    rate(app_client, world, new_requirement(app_client))
    rate(app_client, world, rust_role(app_client))
    page = app_client.get("/people/table", headers=HTMX).text
    assert badge("Backend developer · 10/10", "success") in page
    assert "Rust role" not in page and "Not rated yet" not in page


def test_a_person_who_fits_nothing_is_told_apart_from_one_not_rated(app_client, world):
    ready_resume(app_client, world)
    rate(app_client, world, rust_role(app_client))
    page = app_client.get("/people").text
    assert "Fits none yet" in page and "Not rated yet" not in page


def test_person_page_shows_what_each_cv_fits(app_client, world):
    resume = ready_resume(app_client, world)
    rate(app_client, world, new_requirement(app_client))
    rate(app_client, world, rust_role(app_client))
    page = app_client.get(f"/people/{resume.person_id}").text
    assert badge("Python") in page
    files = page[page.index('id="person-files"'):]
    assert badge("Backend developer · 10/10", "success") in files and "Rust role ·" not in files
    ratings = page[page.index('id="person-ratings"'):page.index('class="ui-badge-list', page.index("Skills</h2>"))]
    assert badge("Fits", "success") in ratings and badge("Below pass score") in ratings


def test_people_screens_refresh_while_cvs_are_being_rated(app_client, world):
    resume = ready_resume(app_client, world)
    post(app_client, "/requirements", requirement_form(must_have="Builds APIs"))
    [requirement] = stored(app_client, app_client.app.state.resume_builder.requirements.list)
    post_ids(app_client, f"/requirements/{requirement.id}/rate", resume.id)
    pages = ("/people", f"/people/{resume.person_id}")
    assert all("every 3s" in app_client.get(path).text for path in pages)
    work(app_client, world)
    assert all("every 3s" not in app_client.get(path).text for path in pages)


def test_cv_flow_to_pdf(app_client, world):
    resume_id = ready_resume(app_client, world).id
    requirement_id = new_requirement(app_client)
    response = post(app_client, f"/requirements/{requirement_id}/cv/{resume_id}")
    cv_path = response.headers["hx-redirect"]
    assert "ui-progress" in app_client.get(cv_path).text
    assert app_client.get(f"{cv_path}/pdf").status_code == 409
    work(app_client, world)
    page = app_client.get(cv_path).text
    assert "ui-cv" in page and "Removed" in page and "Rust" in page and "Check the summary" in page
    download = app_client.get(f"{cv_path}/pdf")
    assert download.content.startswith(b"%PDF") and "attachment" in download.headers["content-disposition"]
    assert "asha" in download.headers["content-disposition"].lower()


@pytest.mark.parametrize("path", ["/people/{x}", "/requirements/{x}/matches", "/cv/{x}"])
def test_unknown_ids_are_404(app_client, path):
    assert app_client.get(path.format(x="0" * 32)).status_code == 404


def test_a_long_skill_list_is_summarised_in_the_table(app_client):
    post(app_client, "/requirements", requirement_form(must_have="\n".join(f"skill-{i}" for i in range(40))))
    page = app_client.get("/requirements").text
    assert "skill-0, skill-1, skill-2 and 37 more" in page and "skill-39" not in page


def test_refreshing_a_person_page_is_not_audited_as_a_view(app_client, world):
    resume = ready_resume(app_client, world)
    page = f"/people/{resume.person_id}"
    app_client.get(page)
    app_client.get(page, headers=HTMX)
    events = stored(app_client, app_client.app.state.resume_builder.audit.recent, 50)
    assert [e.action for e in events].count("person.view") == 1


def test_every_candidate_in_the_results_links_to_their_profile(app_client, world):
    names = [("Asha Rao", "asha"), ("Ben Ode", "ben"), ("Cara Lim", "cara"), ("Dev Nair", "dev")]
    people = [ready_resume(app_client, world, name, f"{short}@example.com", "Python services and SQL work",
                           filename=f"{short}.pdf").person_id for name, short in names]
    requirement_id = new_requirement(app_client)
    rate(app_client, world, requirement_id)
    results = app_client.get(f"/requirements/{requirement_id}/results", headers=HTMX).text
    for person_id in people:
        assert f'href="/people/{person_id}"' in results


def test_a_person_page_lists_every_rating(app_client, world):
    resume = ready_resume(app_client, world)
    page = f"/people/{resume.person_id}"
    assert "Not rated yet" in app_client.get(page).text
    requirement_id = new_requirement(app_client)
    rate(app_client, world, requirement_id)
    shown = app_client.get(page).text
    for text in ("Ratings", "Backend developer", "Combined", "10 / 10", "asha.pdf: 10 / 10",
                 f'href="/requirements/{requirement_id}/matches"'):
        assert text in shown


def choose_url(resume) -> str:
    return f"/people/{resume.person_id}/cv/{resume.id}/choose"


def titled(client, title: str, must: str) -> str:
    post(client, "/requirements", requirement_form(title=title, must_have=must, nice_to_have=""))
    found = stored(client, client.app.state.resume_builder.requirements.list)
    return next(r.id for r in found if r.title == title)


def test_the_person_page_links_to_choosing_for_each_analyzed_cv(app_client, world):
    resume = ready_resume(app_client, world)
    page = app_client.get(f"/people/{resume.person_id}").text
    assert f'href="{choose_url(resume)}"' in page and "Choose requirements" in page
    titled(app_client, "Python role", "Python")
    titled(app_client, "Rust role", "Rust")
    chooser = app_client.get(choose_url(resume)).text
    assert chooser.index("Python role") < chooser.index("Rust role")
    assert badge("Python", "success") in chooser and "/10" not in chooser and "/ 10" not in chooser
    assert "every 3s" not in chooser and world.queue.jobs == []


def test_rate_one_cv_against_several_requirements(app_client, world):
    resume = ready_resume(app_client, world)
    python, apis = titled(app_client, "Python role", "Python"), titled(app_client, "API role", "Builds APIs")
    titled(app_client, "Left out", "SQL")
    started = post_ids(app_client, choose_url(resume), python, apis)
    assert started.headers["hx-redirect"] == f"/people/{resume.person_id}?notice=rating"
    assert kinds(world) == ["batch"] and batch_resumes(app_client, world) == [[resume.id]]
    work(app_client, world)
    page = app_client.get(f"/people/{resume.person_id}?notice=rating").text
    assert "Python role" in page and "API role" in page and "Left out" not in page and "Rating started" in page


def test_choose_page_checks_ownership_analysis_and_ticks(app_client, world):
    resume = ready_resume(app_client, world)
    other = ready_resume(app_client, world, "Ben Ode", "ben@example.com", "SQL tuning", filename="ben.pdf")
    wrong = f"/people/{resume.person_id}/cv/{other.id}/choose"
    assert app_client.get(wrong).status_code == 404 and post(app_client, wrong).status_code == 404
    assert app_client.post(choose_url(resume), headers=HTMX).status_code == 403
    nothing = post(app_client, choose_url(resume))
    assert "Tick at least one requirement." in nothing.text and nothing.headers["hx-reswap"] == "none"
    assert "Nothing to rate" in post_ids(app_client, choose_url(resume), "0" * 32).text
    unread(app_client, resume)
    assert app_client.get(choose_url(resume)).status_code == 404 and world.queue.jobs == []


def test_search_narrows_the_requirements(app_client, world):
    resume = ready_resume(app_client, world)
    titled(app_client, "Python role", "Python")
    titled(app_client, "Rust role", "Rust")
    page = app_client.get(choose_url(resume) + "?q=rust").text
    assert "Rust role" in page and "Python role" not in page


def test_requirements_are_paged_and_searched(app_client):
    for number in range(26):
        post(app_client, "/requirements", requirement_form(title=f"Role {number:02d}"))
    first = app_client.get("/requirements").text
    assert "Page 1 of 2" in first and "Role 25" in first and "Role 00" not in first
    assert "Role 00" in app_client.get("/requirements?page=2").text
    assert "Role 00" in app_client.get("/requirements?page=99").text
    found = app_client.get("/requirements?q=role 07").text
    assert "Role 07" in found and "Role 08" not in found and "Page 1" not in found
    assert "No requirements match" in app_client.get("/requirements?q=cobol").text


def test_people_show_five_fits_and_a_count(app_client, world):
    resume = ready_resume(app_client, world)
    for number in range(7):
        rate(app_client, world, titled(app_client, f"Role {number}", "Python"), resume.id)
    page = app_client.get("/people").text
    assert page.count("10/10") == 5
    assert f'<a class="ui-badge ui-badge--neutral" href="/people/{resume.person_id}">+2 more</a>' in page


def test_results_page_two_keeps_polling_that_page(app_client, world, monkeypatch):
    monkeypatch.setattr("service_kit.paging.PAGE_SIZE", 1)
    first = ready_resume(app_client, world)
    second = ready_resume(app_client, world, "Ben Ode", "ben@example.com", "SQL tuning", filename="ben.pdf")
    requirement_id = titled(app_client, "API role", "Builds APIs")
    post_ids(app_client, f"/requirements/{requirement_id}/rate", first.id, second.id)
    page = app_client.get(f"/requirements/{requirement_id}/matches?page=2").text
    results = page[page.index('id="results-region"'):]
    assert "results?seen=" in results and "page=2" in results.split("hx-trigger")[0]
    assert "Below pass score (2)" in results and results.count('class="ui-match" ') == 1
    assert "Page 2 of 2" in results


def test_choosing_lists_are_paged_apart_from_the_results(app_client, world, monkeypatch):
    monkeypatch.setattr("service_kit.paging.PAGE_SIZE", 1)
    ready_resume(app_client, world)
    ready_resume(app_client, world, "Ben Ode", "ben@example.com", "SQL tuning", filename="ben.pdf")
    requirement_id = titled(app_client, "Python role", "Python")
    base = f"/requirements/{requirement_id}/matches"
    first, second = app_client.get(base).text, app_client.get(base + "?choose=2").text
    assert "asha.pdf" in first and "ben.pdf" not in first and "choose=2" in first
    assert "ben.pdf" in second and "asha.pdf" not in second
    resume = found(app_client, "asha.pdf")
    titled(app_client, "SQL role", "SQL")
    chooser = app_client.get(choose_url(resume)).text
    assert "Page 1 of 2" in chooser and "SQL role" in chooser and "Python role" not in chooser  # newest first on a tie


def test_a_persons_ratings_are_paged_with_fits_first(app_client, world, monkeypatch):
    resume = ready_resume(app_client, world)
    rate(app_client, world, titled(app_client, "Fitting role", "Python"), resume.id)
    rate(app_client, world, titled(app_client, "Rust role", "Rust"), resume.id)
    page = app_client.get(f"/people/{resume.person_id}").text
    table = page[page.index('id="person-ratings"'):]
    assert table.index("Fitting role") < table.index("Rust role")
    monkeypatch.setattr("service_kit.paging.PAGE_SIZE", 1)
    second = app_client.get(f"/people/{resume.person_id}?page=2").text
    table = second[second.index('id="person-ratings"'):second.index("Skills</h2>")]
    assert "Rust role" in table and "Fitting role" not in table


def test_the_person_page_shows_a_failed_rating_and_rates_it_again(app_client, world):
    resume = ready_resume(app_client, world)
    requirement_id = titled(app_client, "API role", "Builds APIs")
    page = f"/people/{resume.person_id}"
    post_ids(app_client, choose_url(resume), requirement_id)
    waiting = app_client.get(page).text
    assert "Queued" in waiting and "Not checked yet" in waiting and "Rate again" not in waiting
    world.model.failure = "model_unreachable"
    work(app_client, world)
    failed = app_client.get(page).text
    table = failed[failed.index('id="person-ratings"'):failed.index("Skills</h2>")]
    for shown in ("Failed", "cannot be reached", "Not checked yet", "Rate again: asha.pdf",
                  f'hx-post="{choose_url(resume)}"', requirement_id):
        assert shown in table
    assert "Below pass score" not in table
    world.model.failure = None
    post_ids(app_client, choose_url(resume), requirement_id)
    work(app_client, world)
    done = app_client.get(page).text
    assert "Rated" in done and "Below pass score" in done and "Rate again" not in done
