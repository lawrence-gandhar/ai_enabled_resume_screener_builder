"""Taking a test on the portal, from Start to the rating."""

import re
from datetime import timedelta
from html import unescape

import pytest
from service_kit.columns import now

from app.modules.interview_management.models import Attempt, Question
from tests.interview_management.test_portal import MISSING, admin, client, sign_in  # noqa: F401

__all__ = ["admin", "client"]
SECRETS = ("ZZQUOTE", "ZZPASSAGE", "ZZSOURCE")


def prepare(admin, count=2, minutes=20, opened=True):
    """A participant assigned to a requirement with approved questions; the test open unless asked not."""
    asha = admin.participant()
    role = admin.requirement()
    link = admin.assign(asha.id, role)

    async def action(s):
        await s.repository.add(*[Question(
            requirement_id=role, line="Python", text=f"Question {n}?", key=str(n),
            options=[f"right {n}", f"first other {n}", f"second other {n}", f"third other {n}"], correct=0, marks=1,
            status="approved", quote=SECRETS[0], passage=SECRETS[1], document_name=SECRETS[2]) for n in range(count)])
        await s.setups.save("admin", role, {"question_count": str(count), "minutes": str(minutes), "pass_rating": "5"})
        if opened:
            await s.setups.open("admin", role)

    admin(action)
    return asha, role, f"/tests/{link}"


def post(client, path, data=None, token=True):
    token_value = client.cookies.get("portal_csrftoken") if token else "forged" * 10
    return client.post(path, data=(data or {}) | {"_csrf_token": token_value}, follow_redirects=False)


def answer(client, link, question, option):
    headers = {"x-csrftoken": client.cookies.get("portal_csrftoken"), "HX-Request": "true"}
    return client.post(f"{link}/answers", data={"question": question, "option": str(option)}, headers=headers,
                       follow_redirects=False)


def attempts(admin):
    return admin(lambda s: s.repository.find(Attempt))


def rows(admin):
    async def action(s):
        [attempt] = await s.repository.find(Attempt)
        return await s.attempts.questions(attempt.id)

    return admin(action)


def page(client, link):
    return unescape(client.get(link).text)


def test_start_answer_submit_and_see_the_rating(client, admin):
    _, _, link = prepare(admin)
    sign_in(client)
    assert "Ready" in client.get("/").text
    instructions = page(client, link)
    for shown in ("2 questions", "20 minutes", "The clock keeps running if you close the page.", "Start"):
        assert shown in instructions
    assert "Question 0?" not in instructions and attempts(admin) == []
    assert post(client, f"{link}/start").headers["location"] == link
    quiz = page(client, link)
    assert "Question 0?" in quiz and "Question 1?" in quiz and "data-seconds=" in quiz and "Submit" in quiz
    assert "In progress" in client.get("/").text
    first, second = rows(admin)
    assert answer(client, link, first.id, first.correct).status_code == 204
    # The second answer arrives only with the submission, as after a failed save.
    sent = {"attempt": attempts(admin)[0].id, f"q_{first.id}": str(first.correct),
            f"q_{second.id}": str((second.correct + 1) % 4)}
    assert post(client, f"{link}/submit", sent).headers["location"] == link
    result = page(client, link)
    for shown in ("1 of 2", "5.0 / 10", "Passed", "My tests"):
        assert shown in result
    assert "Question 0?" not in result and "Start again" not in result and "Time ran out" not in result
    listed = client.get("/").text
    assert "Passed · 5.0" in listed


def test_returning_resumes_with_saved_answers(client, admin):
    _, _, link = prepare(admin)
    sign_in(client)
    post(client, f"{link}/start")
    first = rows(admin)[0]
    answer(client, link, first.id, 2)
    sign_in(client)
    quiz = client.get(link).text
    assert f'name="q_{first.id}" value="2" checked' in quiz and quiz.count(" checked") == 1
    post(client, f"{link}/start")
    assert len(attempts(admin)) == 1


def test_no_portal_reply_reveals_the_correct_answer(client, admin):
    _, role, link = prepare(admin)
    sign_in(client)
    seen = [client.get("/").text, client.get(link).text]
    seen.append(post(client, f"{link}/start").text)
    quiz = client.get(link).text
    seen.append(quiz)
    first = rows(admin)[0]
    for option in (first.correct, (first.correct + 1) % 4):
        reply = answer(client, link, first.id, option)
        assert reply.content == b""
        seen.append(str(dict(reply.headers)))
    # Apart from their wording and position, the four options are written alike.
    labels = re.findall(r'<label class="ui-quiz__option">.*?</label>', quiz, re.DOTALL)
    shapes = {re.sub(r"(right|(first|second|third) other) [0-9]|q_[0-9a-f]+|[0-9a-f]{32}| checked|[0-9]", "", x)
              for x in labels}
    assert len(labels) == 8 and len(shapes) == 1
    seen.append(post(client, f"{link}/submit", {"attempt": attempts(admin)[0].id}).text)
    seen += [client.get(link).text, client.get("/").text]
    for text in seen:
        assert "correct" not in text.lower() and not any(secret in text for secret in SECRETS)
    assert not any("right " in text for text in seen[-3:])  # nothing of the questions afterwards


def test_a_closed_test_cannot_be_started(client, admin):
    _, _, link = prepare(admin, opened=False)
    sign_in(client)
    assert "This test isn't open yet." in page(client, link) and "Not open" in client.get("/").text
    assert post(client, f"{link}/start").headers["location"] == link
    assert attempts(admin) == []


def test_another_attempt_only_when_allowed(client, admin):
    _, role, link = prepare(admin)
    sign_in(client)
    post(client, f"{link}/start")
    attempt = attempts(admin)[0]
    post(client, f"{link}/submit", {"attempt": attempt.id})
    post(client, f"{link}/start")
    assert len(attempts(admin)) == 1 and "Not passed" in page(client, link)
    admin(lambda s: s.attempts.allow_retake("admin", attempt.id))
    assert "Start again" in page(client, link) and "Ready" in client.get("/").text
    post(client, f"{link}/start")
    assert len(attempts(admin)) == 2 and "Question 0?" in page(client, link)
    # A page left open from the first attempt cannot finish the second.
    post(client, f"{link}/submit", {"attempt": attempt.id})
    assert sorted(a.status for a in attempts(admin)) == ["open", "submitted"]


def test_another_participant_cannot_answer_or_submit(client, admin):
    _, _, link = prepare(admin)
    admin.participant("ben")
    sign_in(client)
    post(client, f"{link}/start")
    first, attempt = rows(admin)[0], attempts(admin)[0]
    sign_in(client, "ben")
    for reply in (client.get(link, follow_redirects=False), post(client, f"{link}/start"),
                  answer(client, link, first.id, 1),
                  post(client, f"{link}/submit", {"attempt": attempt.id, f"q_{first.id}": "1"})):
        assert reply.status_code == 404 and "Question 0?" not in reply.text
    assert len(attempts(admin)) == 1 and attempts(admin)[0].status == "open"
    assert rows(admin)[0].chosen is None


@pytest.mark.parametrize("sent", [{"question": "nothing", "option": "1"}, {"option": "1"}, {"question": "x"},
                                  {"question": "x", "option": "nine"}])
def test_an_unusable_answer_is_refused(client, admin, sent):
    _, _, link = prepare(admin)
    sign_in(client)
    post(client, f"{link}/start")
    reply = client.post(f"{link}/answers", data=sent,
                        headers={"x-csrftoken": client.cookies.get("portal_csrftoken")})
    assert reply.status_code == 409


def test_a_post_without_a_csrf_token_is_refused(client, admin):
    _, _, link = prepare(admin)
    sign_in(client)
    for path in (f"{link}/start", f"{link}/submit", f"{link}/answers"):
        assert post(client, path, token=False).status_code == 403
    assert attempts(admin) == []


def test_a_late_page_shows_the_result(client, admin):
    _, _, link = prepare(admin)
    sign_in(client)
    post(client, f"{link}/start")
    first, attempt = rows(admin)[0], attempts(admin)[0]
    answer(client, link, first.id, first.correct)
    admin(lambda s: s.repository.change(Attempt, attempt.id, deadline=now() - timedelta(minutes=1)))
    assert answer(client, link, first.id, 0).status_code == 409
    result = page(client, link)
    assert "Time ran out" in result and "1 of 2" in result and "Question 0?" not in result


def test_a_deleted_requirement_stops_the_running_test(client, admin):
    _, role, link = prepare(admin)
    sign_in(client)
    post(client, f"{link}/start")
    first = rows(admin)[0]
    from app.modules.resume_builder.models import Requirement

    admin(lambda s: s.repository.remove(Requirement, Requirement.id == role))
    assert answer(client, link, first.id, 1).status_code == 404 and MISSING in page(client, link)


def test_the_page_can_ask_the_server_how_long_is_left(client, admin):
    _, _, link = prepare(admin)
    admin.participant("ben")
    sign_in(client)
    assert client.get(f"{link}/time").json() == {"seconds": 0}
    post(client, f"{link}/start")
    assert f'data-sync="{link}/time"' in client.get(link).text
    assert 1190 <= client.get(f"{link}/time").json()["seconds"] <= 1200
    attempt = attempts(admin)[0]
    admin(lambda s: s.repository.change(Attempt, attempt.id, deadline=now() + timedelta(seconds=90)))
    assert 80 <= client.get(f"{link}/time").json()["seconds"] <= 90
    sign_in(client, "ben")
    assert client.get(f"{link}/time").status_code == 404
    sign_in(client)
    admin(lambda s: s.repository.change(Attempt, attempt.id, deadline=now() - timedelta(minutes=1)))
    assert client.get(f"{link}/time").json() == {"seconds": 0}
    assert attempts(admin)[0].status == "expired"
