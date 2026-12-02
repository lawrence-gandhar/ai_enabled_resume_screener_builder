import pytest
from litestar.stores.memory import MemoryStore
from litestar.testing import TestClient
from service_kit.auth.limiter import MemoryLoginLimiter
from service_kit.db import Base
from sqlalchemy import create_engine

from app.main import create_app
from app.modules.interview_management.models import Question
from tests.interview_management.test_generation import Model
from tests.resume_builder.fakes import MemoryVectorStore, pdf

HTMX = {"HX-Request": "true"}
BASE = "/interview/documents"
TEXT = "Python is a programming language used for services and data work."


@pytest.fixture
def client(world):
    Base.metadata.create_all(create_engine(world.settings.database_url.get_secret_value().replace("+aiosqlite", "")))

    async def ok() -> None:
        return None

    model = world.model
    app = create_app(world.settings, stores={"sessions": MemoryStore()}, limiter=MemoryLoginLimiter(),
                     health_checks={"database": ok, "redis": ok}, queue=world.queue, embedder=world.embedder,
                     model=model, vectors=MemoryVectorStore(), model_status=model, document_vectors=world.vectors)
    with TestClient(app) as test_client:
        test_client.get("/login")
        test_client.post("/login", data={"username": "admin", "password": "correct-horse-battery",
                                         "_csrf_token": test_client.cookies.get("app_csrftoken")})
        yield test_client


def post(client, path, data=None, files=None):
    headers = HTMX | {"x-csrftoken": client.cookies.get("app_csrftoken")}
    return client.post(path, data=data or {}, files=files, headers=headers, follow_redirects=False)


def upload(client, *files):
    return post(client, BASE, files=[("files", (name, data, "application/pdf")) for name, data in files])


def documents(client):
    with client.portal() as portal:
        return portal.call(client.app.state.interviews.documents.list)


def work(client, world):
    """Run every queued job, as the worker would."""
    while world.queue.jobs:
        kind, item = world.queue.jobs.pop(0)
        with client.portal() as portal:
            portal.call(client.app.state.interviews.run_job, kind, item)


def test_uploads_are_listed_as_not_vectorized(client, world):
    reply = upload(client, ("guide.pdf", pdf(TEXT)))
    assert reply.status_code == 200 and "1 document uploaded" in reply.text
    page = client.get(BASE).text
    for shown in ("guide.pdf", "Not vectorized", "Vectorize selected", "Vectorize all"):
        assert shown in page
    assert "every 3s" not in page and world.queue.jobs == []


def test_vectorize_all_queues_each_pending_file_and_shows_ready(client, world):
    upload(client, ("a.pdf", pdf("First " + TEXT)), ("b.pdf", pdf("Second " + TEXT)))
    started = post(client, f"{BASE}/vectorize", {"all": "1"}).text
    assert "Vectorizing 2 documents." in started and "every 3s" in started
    assert sorted(kind for kind, _ in world.queue.jobs) == ["vectorize", "vectorize"]
    work(client, world)
    page = client.get(f"{BASE}/table", headers=HTMX).text
    assert "Ready" in page and "Vectorize all" not in page and "every 3s" not in page


def test_vectorize_one_and_nothing_chosen(client, world):
    upload(client, ("a.pdf", pdf("First " + TEXT)), ("b.pdf", pdf("Second " + TEXT)))
    assert "Tick at least one document." in post(client, f"{BASE}/vectorize").text and world.queue.jobs == []
    one = documents(client)[0]
    post(client, f"{BASE}/vectorize", {"ids": one.id})
    assert world.queue.jobs == [("vectorize", one.id)]
    assert "Nothing to vectorize" in post(client, f"{BASE}/vectorize", {"ids": "0" * 32}).text


def test_a_failure_shows_its_reason(client, world):
    upload(client, ("a.pdf", pdf(TEXT)))
    world.embedder.failure = "model_unreachable"
    post(client, f"{BASE}/vectorize", {"all": "1"})
    work(client, world)
    page = client.get(BASE).text
    assert "Failed" in page and "The AI gateway cannot be reached" in page and "Vectorize selected" in page


def test_upload_problems_are_explained(client):
    assert "Choose at least one PDF" in post(client, BASE, {"x": "1"}, files=[("other", ("a", b"", "text/plain"))]).text
    assert "at most 20" in upload(client, *[(f"{i}.pdf", b"x") for i in range(21)]).text
    assert "notes.txt: This is not a PDF file." in upload(client, ("notes.txt", b"hello")).text


def test_search_narrows_the_table(client):
    upload(client, ("python.pdf", pdf("First " + TEXT)), ("cooking.pdf", pdf("Second " + TEXT)))
    table = client.get(f"{BASE}/table?q=cook", headers=HTMX).text.split('id="documents-table"')[1]
    assert "cooking.pdf" in table and "python.pdf" not in table
    assert "No documents match your search." in client.get(f"{BASE}/table?q=zzz", headers=HTMX).text


def test_delete_removes_a_document(client):
    upload(client, ("guide.pdf", pdf(TEXT)))
    reply = post(client, f"{BASE}/{documents(client)[0].id}/delete")
    assert "guide.pdf deleted." in reply.text and documents(client) == []


def test_file_names_are_escaped(client):
    upload(client, ("<script>x</script>.pdf", pdf(TEXT)))
    assert "<script>x" not in client.get(BASE).text


@pytest.mark.parametrize("path", [BASE, f"{BASE}/table"])
def test_pages_need_a_login(client, path):
    client.cookies.clear()
    assert client.get(path, follow_redirects=False).status_code == 303


@pytest.mark.parametrize("path", [BASE, f"{BASE}/vectorize", f"{BASE}/x/delete"])
def test_posts_need_a_login_and_csrf(client, path):
    assert client.post(path, headers=HTMX).status_code == 403
    client.cookies.clear()
    assert client.post(path, follow_redirects=False).status_code in (303, 403)


def test_the_dashboard_counts_documents(client):
    upload(client, ("guide.pdf", pdf(TEXT)))
    page = client.get("/").text
    for shown in ("Interview Management", "Documents", "Vectorized", "Failed documents"):
        assert shown in page


REQUIREMENTS = "/interview/requirements"


def requirement(client, title="Python developer"):
    post(client, "/requirements", {"title": title, "must_have": "Python"})
    with client.portal() as portal:
        listed = portal.call(client.app.state.resume_builder.requirements.list)
    return next(r.id for r in listed if r.title == title)


def one_document(client, name="guide.pdf", text=TEXT):
    upload(client, (name, pdf(text)))
    return next(d.id for d in documents(client) if d.filename == name)


def test_a_requirement_is_ticked_on_a_document_and_unticked_on_the_requirement(client):
    role, document = requirement(client), one_document(client)
    page = client.get(f"{BASE}/{document}/requirements").text
    assert "Python developer" in page and f'name="shown" value="{role}"' in page and "checked" not in page
    saved = post(client, f"{BASE}/{document}/requirements", {"shown": role, "ids": role})
    assert saved.headers["HX-Redirect"] == f"{BASE}?notice=linked"
    listed = client.get(f"{BASE}?notice=linked").text
    assert "Links saved." in listed and "Python developer" in listed
    page = client.get(f"{REQUIREMENTS}/{role}").text
    assert "guide.pdf" in page and "checked" in page
    saved = post(client, f"{REQUIREMENTS}/{role}/documents", {"shown": document})
    assert saved.headers["HX-Redirect"] == f"{REQUIREMENTS}/{role}?notice=linked"
    assert "Python developer" not in client.get(BASE).text


def test_the_interviews_list_counts_linked_and_ready_documents(client, world):
    role = requirement(client)
    first, second = one_document(client), one_document(client, "more.pdf", "More " + TEXT)
    post(client, f"{BASE}/vectorize", {"ids": first})
    work(client, world)
    post(client, f"{REQUIREMENTS}/{role}/documents",
         {"shown": [first, second], "ids": [first, second]})
    page = client.get(REQUIREMENTS).text
    cells = page.split("Python developer")[1].split("</tr>")[0]
    assert "<td>2</td>" in cells and "<td>1</td>" in cells


def test_search_on_a_choosing_page_keeps_other_links(client):
    first, second = requirement(client, "Python developer"), requirement(client, "Data analyst")
    document = one_document(client)
    post(client, f"{BASE}/{document}/requirements", {"shown": [first, second], "ids": [first, second]})
    page = client.get(f"{BASE}/{document}/requirements?q=data").text
    assert "Data analyst" in page and "Python developer" not in page
    post(client, f"{BASE}/{document}/requirements", {"shown": second})
    listed = client.get(BASE).text
    assert "Python developer" in listed and "Data analyst" not in listed


def test_a_deleted_requirement_leaves_the_pages_working(client):
    role, document = requirement(client), one_document(client)
    post(client, f"{BASE}/{document}/requirements", {"shown": role, "ids": role})
    post(client, f"/requirements/{role}/delete")
    for path in (BASE, REQUIREMENTS, f"{BASE}/{document}/requirements"):
        page = client.get(path)
        assert page.status_code == 200 and "Python developer" not in page.text
    assert client.get(f"{REQUIREMENTS}/{role}").status_code == 404


def test_empty_choosing_pages_say_what_to_do(client):
    document = one_document(client)
    assert "Add one on Requirements." in client.get(f"{BASE}/{document}/requirements").text
    role = requirement(client)
    post(client, f"{BASE}/{document}/delete")
    assert "Upload them on Documents." in client.get(f"{REQUIREMENTS}/{role}").text


@pytest.mark.parametrize("path", [REQUIREMENTS, f"{REQUIREMENTS}/x", f"{BASE}/x/requirements"])
def test_linking_pages_need_a_login(client, path):
    client.cookies.clear()
    assert client.get(path, follow_redirects=False).status_code == 303


def prepared(client, world):
    """A requirement with one vectorized, linked document, and a model that writes questions."""
    world.model.reply = Model()
    role, document = requirement(client), one_document(client)
    post(client, f"{BASE}/vectorize", {"ids": document})
    work(client, world)
    post(client, f"{BASE}/{document}/requirements", {"shown": role, "ids": role})
    return role, f"{REQUIREMENTS}/{role}/questions"


def stored_questions(client, role, status="draft"):
    with client.portal() as portal:
        return portal.call(client.app.state.interviews.questions.list, role, status)


def generated(client, world, count="2"):
    role, path = prepared(client, world)
    post(client, f"{path}/generate", {"count": count})
    work(client, world)
    return role, path


def edit_form(**changes):
    return {"text": "Changed question?", "option_0": "a", "option_1": "b", "option_2": "c", "option_3": "d",
            "correct": "3", "marks": "5", "status": "draft", "page": "1"} | changes


def test_generating_shows_progress_then_drafts_with_their_source(client, world):
    role, path = prepared(client, world)
    assert "Generate" in client.get(path).text and "every 3s" not in client.get(path).text
    started = post(client, f"{path}/generate", {"count": "2"}).text
    assert "Writing questions: 0 of 2 added, 0 discarded" in started and "every 3s" in started
    work(client, world)
    page = client.get(path).text
    for shown in ("Question 1?", "Question 2?", "guide.pdf", "Correct", "Added 2 of 2. 0 discarded.", "Draft (2)"):
        assert shown in page
    assert "every 3s" not in page


def test_approve_and_reject_move_questions_between_tabs(client, world):
    role, path = generated(client, world)
    first, second = stored_questions(client, role)
    reply = post(client, f"{path}/{first.id}/approve", {"status": "draft", "page": "1"}).text
    assert "Question 1?" not in reply and "Approved (1)" in reply and "Question 2?" in reply
    post(client, f"{path}/{second.id}/reject", {"status": "draft", "page": "1"})
    approved = client.get(f"{path}?status=approved").text
    assert "Question 1?" in approved and f"{first.id}/approve" not in approved and f"{first.id}/reject" in approved
    rejected = client.get(f"{path}?status=rejected").text
    assert "Question 2?" in rejected and f"{second.id}/reject" not in rejected
    assert "No draft questions" in client.get(path).text
    assert "Approved question" in client.get("/audit").text


def test_editing_in_the_side_panel(client, world):
    role, path = generated(client, world, "1")
    [one] = stored_questions(client, role)
    panel = client.get(f"{path}/{one.id}/edit?status=draft&page=1", headers=HTMX).text
    assert "Question 1?" in panel and 'name="option_3"' in panel and 'value="four"' in panel
    wrong = post(client, f"{path}/{one.id}", edit_form(marks="0"))
    assert "Enter a whole number from 1 to 100." in wrong.text and "Changed question?" in wrong.text
    saved = post(client, f"{path}/{one.id}", edit_form())
    assert saved.headers["HX-Redirect"] == f"{path}?status=draft&notice=saved"
    page = client.get(f"{path}?status=draft&notice=saved").text
    assert "Changed question?" in page and "5 marks" in page and "Changes saved." in page


@pytest.mark.parametrize(("count", "said"), [("0", "from 1 to 50"), ("51", "from 1 to 50")])
def test_a_bad_count_is_explained(client, world, count, said):
    _, path = prepared(client, world)
    assert said in post(client, f"{path}/generate", {"count": count}).text and world.queue.jobs == []


def test_no_documents_and_a_failed_run_are_explained(client, world):
    role = requirement(client)
    path = f"{REQUIREMENTS}/{role}/questions"
    assert "Link a vectorized document" in post(client, f"{path}/generate", {"count": "2"}).text
    document = one_document(client)
    post(client, f"{BASE}/vectorize", {"ids": document})
    work(client, world)
    post(client, f"{BASE}/{document}/requirements", {"shown": role, "ids": role})
    post(client, f"{path}/generate", {"count": "2"})
    world.model.failure = "model_unreachable"
    work(client, world)
    assert "The AI gateway cannot be reached" in client.get(path).text


def test_question_text_is_escaped(client, world):
    role, path = prepared(client, world)
    writer = world.model.reply
    writer.change = lambda q: q | {"question": "<script>x</script>?"}
    post(client, f"{path}/generate", {"count": "1"})
    work(client, world)
    page = client.get(path).text
    assert "<script>x" not in page and "&lt;script&gt;x" in page


def test_a_removed_source_is_said(client, world):
    role, path = generated(client, world, "1")
    [one] = stored_questions(client, role)
    post(client, f"{path}/{one.id}/approve", {"status": "draft", "page": "1"})
    post(client, f"{BASE}/{documents(client)[0].id}/delete")
    assert "source removed" in client.get(f"{path}?status=approved").text


def test_questions_are_reached_from_the_interview_pages_and_counted(client, world):
    role, path = generated(client, world, "1")
    [one] = stored_questions(client, role)
    post(client, f"{path}/{one.id}/approve", {"status": "draft", "page": "1"})
    listed = client.get(REQUIREMENTS).text
    assert f'href="{path}"' in listed and "Approved" in listed
    assert f'href="{path}"' in client.get(f"{REQUIREMENTS}/{role}").text
    assert "Approved questions" in client.get("/").text


def test_an_unknown_requirement_or_status(client, world):
    assert client.get(f"{REQUIREMENTS}/{'0' * 32}/questions").status_code == 404
    _, path = generated(client, world, "1")
    assert "Question 1?" in client.get(f"{path}?status=nonsense").text


@pytest.mark.parametrize("path", ["questions", "questions/region", "questions/x/edit"])
def test_question_pages_need_a_login(client, path):
    client.cookies.clear()
    assert client.get(f"{REQUIREMENTS}/x/{path}", follow_redirects=False).status_code == 303


@pytest.mark.parametrize("path", ["generate", "x", "x/approve", "x/reject"])
def test_question_posts_need_a_login_and_csrf(client, path):
    address = f"{REQUIREMENTS}/x/questions/{path}"
    assert client.post(address, headers=HTMX).status_code == 403
    client.cookies.clear()
    assert client.post(address, follow_redirects=False).status_code in (303, 403)


def test_the_upload_area_states_both_limits(client):
    for path in (BASE, "/people"):
        assert "PDF files up to 100 MB each, 20 at a time and 200 MB in all." in client.get(path).text


def test_an_upload_too_large_altogether_is_refused(client):
    assert client.app.request_max_body_size == 201 * 1024 * 1024


def test_a_shortfall_is_explained(client, world):
    role, path = prepared(client, world)
    world.model.reply = lambda schema, prompt: {"questions": []}
    post(client, f"{path}/generate", {"count": "2"})
    work(client, world)
    page = client.get(path).text
    assert "Added 0 of 2. 0 discarded." in page and "did not give enough usable questions" in page


PEOPLE = "/interview/participants"
SECRET = "open-sesame-42"


def participants(client):
    with client.portal() as portal:
        return portal.call(client.app.state.interviews.participants.list)


def add_participant(client, **values):
    return post(client, PEOPLE, {"name": "Asha Rao", "username": "asha", "kind": "candidate",
                                 "password": SECRET} | values)


def test_adding_a_participant_shows_the_password_once(client):
    assert "Add participant" in client.get(PEOPLE).text
    form = client.get(f"{PEOPLE}/new").text
    assert 'name="username"' in form and 'type="password"' in form and "Candidate" in form
    made = add_participant(client).text
    assert f'value="{SECRET}"' in made and "This password is shown only once." in made and "data-copy" in made
    row = participants(client)[0]
    page = client.get(PEOPLE).text
    assert "Asha Rao" in page and "asha" in page and "Enabled" in page and SECRET not in page
    for address in (f"{PEOPLE}/{row.id}/edit", f"{PEOPLE}/{row.id}/password", "/audit", "/"):
        assert SECRET not in client.get(address).text
    assert "Added participant" in client.get("/audit").text


def test_a_refused_form_keeps_the_values_but_not_the_password(client):
    refused = add_participant(client, username="x", password="topsecret-99").text
    assert "Use 3 to 64 letters" in refused and 'value="Asha Rao"' in refused
    assert "topsecret-99" not in refused and participants(client) == []


def test_reset_disable_enable_and_delete(client):
    add_participant(client)
    row = participants(client)[0]
    base = f"{PEOPLE}/{row.id}"
    assert "Use at least 8 characters." in post(client, f"{base}/password", {"password": "abc"}).text
    reset = post(client, f"{base}/password", {"password": ""}).text
    assert "This password is shown only once." in reset
    assert participants(client)[0].password_hash != row.password_hash
    saved = post(client, base, {"name": "Asha R", "kind": "staff"})
    assert saved.headers["hx-redirect"] == f"{PEOPLE}?notice=saved"
    assert "Staff" in client.get(PEOPLE).text
    assert post(client, f"{base}/disable").headers["hx-redirect"] == f"{PEOPLE}?notice=disabled"
    page = client.get(f"{PEOPLE}?notice=disabled").text
    assert "Participant disabled." in page and "Disabled" in page and f"{base}/enable" in page
    post(client, f"{base}/enable")
    assert participants(client)[0].enabled
    assert "Delete this participant, their test assignments and results?" in client.get(PEOPLE).text
    assert post(client, f"{base}/delete").headers["hx-redirect"] == f"{PEOPLE}?notice=deleted"
    assert participants(client) == []
    assert post(client, f"{base}/delete").status_code == 404


def test_participant_names_are_shown_as_text_and_searched(client):
    add_participant(client, name="<script>alert(1)</script>")
    add_participant(client, name="Ben", username="ben@x.com")
    page = client.get(PEOPLE).text
    assert "<script>alert(1)" not in page and "&lt;script&gt;" in page
    found = client.get(f"{PEOPLE}?q=BEN@").text
    assert "ben@x.com" in found and "&lt;script&gt;" not in found
    assert "No participants match your search." in client.get(f"{PEOPLE}?q=zzz").text
    assert "Participants" in client.get("/").text


def reload_settings(client, **changes):
    """Save and Reload, as the Admin does on the Settings page; the next request reads the new values."""
    service = client.app.state.settings_service

    async def change():
        draft = await service.draft()
        # The tests run with no gateway set up; the page asks for an address and both models to save.
        gateway = {"gateway_url": "http://gateway:4000", "chat_model": "chat-a", "embed_model": "embed-a"}
        await service.save("admin", draft.values | gateway | {"chat_key": "", "embed_key": ""} | changes)
        await service.reload("admin", anyway=True)  # no gateway here to test against

    with client.portal() as portal:
        portal.call(change)


def test_the_assignment_page_shows_each_link(client, world):
    reload_settings(client, portal_url="https://tests.example/")  # the link address is read live
    role = requirement(client)
    base = f"{REQUIREMENTS}/{role}/participants"
    assert "No participants yet. Add them on Participants." in client.get(base).text
    add_participant(client)
    one = participants(client)[0]
    page = client.get(base).text
    assert "Python developer" in page and "Save participants" in page and "Nobody is assigned yet." in page
    saved = post(client, base, {"shown": one.id, "ids": one.id})
    assert saved.headers["hx-redirect"] == f"{base}?notice=assigned"
    with client.portal() as portal:
        found = portal.call(client.app.state.interviews.assignments.for_requirement, role)
    page = client.get(f"{base}?notice=assigned").text
    assert f'value="https://tests.example/tests/{found[0][0].id}"' in page
    assert "Participants saved." in page and "checked" in page and "Enabled" in page
    listed = client.get(REQUIREMENTS).text
    assert "Participants" in listed and f'href="{base}"' in listed
    assert client.get(f"{REQUIREMENTS}/nothing/participants").status_code == 404


def test_setting_up_and_opening_a_test(client, world):
    role = requirement(client)
    base = f"{REQUIREMENTS}/{role}/test"
    page = client.get(base).text
    assert "Closed" in page and 'name="question_count" type="number"' in page and 'value="10"' in page
    assert "0 approved questions" in page and "Open test" in page
    refused_open = post(client, f"{base}/open")
    assert "Approve at least 10 questions first. 0 are approved." in refused_open.text
    assert "Enter a whole number from 1 to 180." in post(client, base, {
        "question_count": "1", "minutes": "999", "pass_rating": "5"}).text
    saved = post(client, base, {"question_count": "1", "minutes": "15", "pass_rating": "5"})
    assert saved.headers["hx-redirect"] == f"{base}?notice=saved"
    with client.portal() as portal:
        portal.call(client.app.state.interviews.repository.add, Question(
            requirement_id=role, line="Python", text="What is it?", key="k", options=["a", "b", "c", "d"],
            correct=0, status="approved", quote="q", passage="p", document_name="guide.pdf"))
    assert post(client, f"{base}/open").headers["hx-redirect"] == f"{base}?notice=opened"
    page = client.get(f"{base}?notice=opened").text
    assert "Test opened." in page and "Close test" in page and "1 approved question<" in page
    listed = client.get(REQUIREMENTS).text
    assert f'href="{base}"' in listed and ">Open<" in listed.replace("</i>", "<")
    with client.portal() as portal:
        found = portal.call(client.app.state.interviews.repository.find, Question)
        portal.call(client.app.state.interviews.questions.reject, "admin", role, found[0].id)
    assert "This test cannot be started" in client.get(base).text
    assert post(client, f"{base}/close").headers["hx-redirect"] == f"{base}?notice=closed"
    assert client.get(f"{REQUIREMENTS}/nothing/test").status_code == 404
