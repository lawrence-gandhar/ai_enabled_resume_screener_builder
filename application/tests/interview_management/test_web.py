import pytest
from litestar.stores.memory import MemoryStore
from litestar.testing import TestClient
from service_kit.auth.limiter import MemoryLoginLimiter
from service_kit.db import Base
from sqlalchemy import create_engine

from app.main import create_app
from tests.resume_builder.fakes import FakeModel, MemoryVectorStore, pdf

HTMX = {"HX-Request": "true"}
BASE = "/interview/documents"
TEXT = "Python is a programming language used for services and data work."


@pytest.fixture
def client(world):
    Base.metadata.create_all(create_engine(world.settings.database_url.get_secret_value().replace("+aiosqlite", "")))

    async def ok() -> None:
        return None

    model = FakeModel()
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
    assert "Failed" in page and "Ollama cannot be reached" in page and "Vectorize selected" in page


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
