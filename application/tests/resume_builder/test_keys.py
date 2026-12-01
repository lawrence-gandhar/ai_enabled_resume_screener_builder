import pytest

from app.modules.resume_builder.people import models
from app.modules.resume_builder.people.keys import skill_key
from app.modules.resume_builder.people.kinds import KINDS, items_of
from app.modules.resume_builder.people.schema import Extraction, Section, Skill


def test_spacing_case_and_punctuation_do_not_matter():
    assert skill_key("React.js") == skill_key("react JS") == "reactjs"


@pytest.mark.parametrize(("one", "other"), [("C", "C++"), ("C++", "C#"), ("C", "C#"), ("Java", "JavaScript")])
def test_different_skills_keep_different_keys(one, other):
    assert skill_key(one) != skill_key(other)


def test_every_kind_has_a_table_and_a_key():
    assert [k.name for k in KINDS.values()] == [
        "skill", "experience", "education", "certification", "project", "section"]
    assert KINDS["skill"].table is models.PersonSkill
    assert KINDS["experience"].key({"title": "Developer", "employer": "Acme Ltd", "start": "2020"}) == (
        "developer|acmeltd|2020")


def test_a_key_fits_its_column():
    assert len(KINDS["section"].key({"heading": "Awards", "entry": "a" * 2000})) == 500


def test_a_section_becomes_one_item_per_entry():
    found = Extraction(sections=[Section(heading="Languages", entries=["Hindi", "French", " "])],
                       skills=[Skill(name="Python"), Skill(name="  ")])
    items = items_of(found)
    assert [i["entry"] for i in items["section"]] == ["Hindi", "French"]
    assert len({KINDS["section"].key(i) for i in items["section"]}) == 2
    assert [i["name"] for i in items["skill"]] == ["Python"] and items["project"] == []
