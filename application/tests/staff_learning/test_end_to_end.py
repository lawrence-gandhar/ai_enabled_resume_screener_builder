"""One staff member's whole journey, and the Admin's view of it, through the real application."""

import re
from html import unescape

from app.modules.interview_management.models import Attempt, AttemptQuestion
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.interview_management.test_portal import SECRET
from tests.staff_learning.test_staff_web import PASSAGE, begin, document, finish, post, prepare
from tests.test_staff_auth import ADMIN_PASSWORD, admin, get, sign_in, web  # noqa: F401  (fixtures and helpers)


def stored(admin, participant_id):
    """Every attempt of the person as the database holds it, with its chosen answers, by number."""
    async def read(s):
        found = {}
        for a in await s.repository.find(Attempt, Attempt.participant_id == participant_id):
            questions = await s.repository.find(AttemptQuestion, AttemptQuestion.attempt_id == a.id)
            found[a.number] = ({"marks": a.marks, "total": a.total, "rating_tenths": a.rating_tenths,
                                "submitted_at": a.submitted_at, "status": a.status},
                               sorted((q.position, q.chosen, q.correct, tuple(q.options)) for q in questions))
        return found

    return admin(read)


def test_staff_journey(admin, web, world):  # noqa: F811
    candidate = admin.participant("sam")
    admin(lambda s: s.participants.update("admin", candidate.id, {"name": "Sam", "kind": "staff"}))
    rid = prepare(admin, "Python developer")
    doc_id = document(admin, world, rid, "guide.pdf")
    admin.assign(candidate.id, rid)

    sign_in(web, "sam", SECRET)
    empty = web.get("/staff").text
    assert "Tests taken" in empty and "ui-progress-card" not in empty

    address = begin(web, rid)
    finish(web, address)
    review = unescape(web.get(f"{address}/result").text)
    assert PASSAGE in review and "guide.pdf" in review and "1 of 3" in review

    before = stored(admin, candidate.id)[1]
    second, third = finish(web, begin(web, rid)), finish(web, begin(web, rid))
    assert len({address, second, third}) == 3
    after = stored(admin, candidate.id)
    assert sorted(after) == [1, 2, 3] and after[1] == before  # attempt 1 is untouched by the retakes

    results = web.get("/staff/results").text
    assert results.count('/result"') == 3
    card = web.get("/staff").text
    assert card.count('class="ui-progress-card"') == 1 and "Python developer" in card
    assert "Best" in card and "Latest" in card and "3.3" in card

    download = web.get(f"/staff/materials/{doc_id}")
    assert download.status_code == 200 and download.content.startswith(b"%PDF")

    post(web, "/logout")
    assert sign_in(web, "admin", ADMIN_PASSWORD).status_code == 303
    page = unescape(web.get(f"/learning/staff/{candidate.id}").text)
    assert page.count("1 of 3") == 3 and "Python developer" in page
    listing = unescape(web.get("/learning/staff").text)
    row = re.search(r"<tr>(?:(?!</tr>).)*Sam.*?</tr>", listing, re.S).group(0)
    assert [c.strip() for c in re.findall(r"<td>(.*?)</td>", row, re.S)[1:3]] == ["3", "0"]
    assert "Staff members" in web.get("/").text and get(web, "/learning/staff").status_code == 200
