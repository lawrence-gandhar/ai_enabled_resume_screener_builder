"""Participant accounts: what may be saved, and who may sign in."""

import pytest
from ai_kit.errors import Rejected
from service_kit.errors import AppError

from app.modules.interview_management.models import Assignment, Participant
from app.modules.interview_management.participants.authenticator import ParticipantAuthenticator
from app.modules.interview_management.participants.passwords import generate_password, hash_password, password_matches
from app.modules.interview_management.participants.service import ParticipantService

SECRET = "open-sesame-42"


def form(**values) -> dict[str, str]:
    return {"name": "Asha Rao", "username": "asha@x.com", "kind": "candidate", "password": SECRET} | values


async def errors(action) -> dict:
    with pytest.raises(Rejected) as refused:
        await action
    return refused.value.errors


def test_hashes_differ_each_time_and_only_match_their_password():
    first, second = hash_password(SECRET), hash_password(SECRET)
    assert first != second and first.startswith("scrypt$16384$8$1$")
    assert password_matches(SECRET, first) and not password_matches(SECRET + "x", first)
    assert not password_matches(SECRET, "plain") and not password_matches(SECRET, "")


def test_generated_passwords_are_long_unlike_and_readable():
    made = {generate_password() for _ in range(50)}
    assert len(made) == 50 and all(len(p) == 12 and p.isalnum() and not set(p) & set("0O1lI") for p in made)


def test_a_password_is_stored_only_as_a_hash(run):
    async def scenario(services):
        row, shown = await services.participants.create("admin", form())
        events = await services.audit.recent(10)
        assert shown == SECRET and SECRET not in str(vars(await services.participants.get(row.id)))
        assert [e.action for e in events] == ["participant.create"] and events[0].target == "asha@x.com"
        assert SECRET not in str([vars(e) for e in events])

    run(scenario)


def test_a_new_participant_is_put_on_the_people_list_with_their_name_and_username_as_email(run):
    class People:
        def __init__(self):
            self.added = []

        async def ensure(self, name, email):
            self.added.append((name, email))

    async def scenario(services):
        people = People()
        participants = ParticipantService(services.repository, services.audit, "admin", people)
        await participants.create("admin", form(name="Diwakar Ojha", username="Diwakar.Ojha@x.com", kind="staff"))
        assert people.added == [("Diwakar Ojha", "diwakar.ojha@x.com")]
        await errors(participants.create("admin", form(username="diwakar.ojha@x.com")))  # refused: nothing added
        assert len(people.added) == 1

    run(scenario)


def test_a_blank_password_is_generated(run):
    async def scenario(services):
        row, shown = await services.participants.create("admin", form(password="  "))
        assert len(shown) == 12 and password_matches(shown, row.password_hash)

    run(scenario)


@pytest.mark.parametrize(("field", "value", "said"), [
    ("name", "  ", "Enter the name."),
    ("username", "ab", "Use 3 to 64 letters, digits, dots, dashes, underscores or @."),
    ("username", "asha rao", "Use 3 to 64 letters, digits, dots, dashes, underscores or @."),
    ("username", "a" * 65, "Use 3 to 64 letters, digits, dots, dashes, underscores or @."),
    ("kind", "boss", "Choose Staff or Candidate."),
    ("password", "short12", "Use at least 8 characters."),
])
def test_every_field_is_checked(run, field, value, said):
    async def scenario(services):
        assert await errors(services.participants.create("admin", form(**{field: value}))) == {field: said}
        assert await services.participants.list() == []

    run(scenario)


@pytest.mark.parametrize("name", [" ASHA@X.com ", " ADMIN "])
def test_taken_usernames_include_other_cases_and_the_admins(run, name):
    async def scenario(services):
        await services.participants.create("admin", form())
        assert await errors(services.participants.create("admin", form(username=name))) == {
            "username": "That username is taken."}

    run(scenario)


def test_sign_in_accepts_spacing_and_case(run):
    async def scenario(services):
        row, _ = await services.participants.create("admin", form(username="  Asha@X.com "))
        auth = ParticipantAuthenticator(services.repository)
        actor = await auth.verify(" ASHA@x.COM ", SECRET)
        assert row.username == "asha@x.com" and actor.name == "asha@x.com" and not actor.is_admin
        assert (await auth.actor_for(actor.session_id)).name == "asha@x.com"
        assert await auth.known_name("Asha@X.com") == "asha@x.com"
        assert await auth.known_name(SECRET) == "unknown"

    run(scenario)


def test_wrong_unknown_and_disabled_accounts_are_refused(run):
    async def scenario(services):
        row, _ = await services.participants.create("admin", form())
        auth = ParticipantAuthenticator(services.repository)
        assert await auth.verify("asha@x.com", "wrong-password") is None
        assert await auth.verify("nobody", SECRET) is None
        assert await auth.actor_for(None) is None and await auth.actor_for("") is None
        await services.participants.set_enabled("admin", row.id, False)
        assert await auth.verify("asha@x.com", SECRET) is None

    run(scenario)


def test_reset_and_disable_end_earlier_sessions(run):
    async def scenario(services):
        people, auth = services.participants, ParticipantAuthenticator(services.repository)
        row, _ = await people.create("admin", form())
        first = (await auth.verify("asha@x.com", SECRET)).session_id
        shown = await people.reset_password("admin", row.id, {"password": ""})
        assert await auth.actor_for(first) is None and await auth.verify("asha@x.com", SECRET) is None
        second = (await auth.verify("asha@x.com", shown)).session_id
        await people.set_enabled("admin", row.id, False)
        assert await auth.actor_for(second) is None
        await people.set_enabled("admin", row.id, True)
        assert await auth.actor_for(second) is None and await auth.verify("asha@x.com", shown)
        assert await errors(people.reset_password("admin", row.id, {"password": "short"})) == {
            "password": "Use at least 8 characters."}
        assert await auth.verify("asha@x.com", shown)

    run(scenario)


def test_changing_keeps_the_username_and_password(run):
    async def scenario(services):
        people = services.participants
        row, _ = await people.create("admin", form())
        await people.update("admin", row.id, {"name": "Asha R", "kind": "staff", "username": "other"})
        changed = await people.get(row.id)
        assert (changed.name, changed.kind, changed.username) == ("Asha R", "staff", "asha@x.com")
        assert changed.password_hash == row.password_hash
        assert changed.session_stamp != row.session_stamp  # a change of kind ends every older session
        await people.update("admin", row.id, {"name": "Asha S", "kind": "staff"})
        assert (await people.get(row.id)).session_stamp == changed.session_stamp  # a rename alone keeps it
        assert await errors(people.update("admin", row.id, {"name": "", "kind": "staff"})) == {
            "name": "Enter the name."}

    run(scenario)


def test_deleting_removes_assignments(run):
    async def scenario(services):
        people = services.participants
        row, _ = await people.create("admin", form())
        await services.repository.add(Assignment(participant_id=row.id, requirement_id="r1"))
        await people.delete("admin", row.id)
        assert await services.repository.find(Assignment) == []
        assert await services.repository.find(Participant) == []
        with pytest.raises(AppError, match="That participant no longer exists"):
            await people.get(row.id)

    run(scenario)
