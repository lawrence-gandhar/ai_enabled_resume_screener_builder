"""The six kinds of detail, described once for extraction, profiles and editing."""

from dataclasses import dataclass

from sqlalchemy import JSON

from app.modules.resume_builder.people.keys import skill_key
from app.modules.resume_builder.people.models import (PersonCertification, PersonEducation, PersonExperience,
                                                      PersonProject, PersonSection, PersonSkill)
from app.modules.resume_builder.people.schema import Extraction

# Keys are in a unique index, which cannot hold text of any size.
KEY_LENGTH = 500


@dataclass(frozen=True)
class Kind:
    name: str
    label: str
    table: type
    fields: tuple[str, ...]
    key_fields: tuple[str, ...]

    def fit(self, values: dict) -> dict:
        """The kind's own fields, with text trimmed of surrounding space."""
        fitted = {}
        for field in self.fields:
            column = self.table.__table__.c[field]
            value = values.get(field)
            if isinstance(column.type, JSON):
                fitted[field] = list(value or [])
            else:
                fitted[field] = str(value or "").strip()
        return fitted

    def key(self, values: dict) -> str:
        return "|".join(skill_key(str(values.get(field) or "")) for field in self.key_fields)[:KEY_LENGTH]


KINDS: dict[str, Kind] = {kind.name: kind for kind in (
    Kind("skill", "Skills", PersonSkill, ("name", "category", "years"), ("name",)),
    Kind("experience", "Experience", PersonExperience, ("title", "employer", "start", "end", "highlights"),
         ("title", "employer", "start")),
    Kind("education", "Education", PersonEducation, ("qualification", "institution", "year"),
         ("qualification", "institution")),
    Kind("certification", "Certifications", PersonCertification, ("name", "issuer", "year"), ("name",)),
    Kind("project", "Projects", PersonProject, ("name", "description", "highlights", "technologies"), ("name",)),
    Kind("section", "Other details", PersonSection, ("heading", "entry"), ("heading", "entry")),
)}


def items_of(found: Extraction) -> dict[str, list[dict]]:
    """An extraction as rows per kind. Items without their main value are left out."""
    rows = {
        "skill": found.skills, "experience": found.experience, "education": found.education,
        "certification": found.certifications, "project": found.projects,
    }
    items = {name: [item.model_dump() for item in values] for name, values in rows.items()}
    items["section"] = [{"heading": section.heading, "entry": entry}
                        for section in found.sections for entry in section.entries]
    # The last key field of a section is its text; elsewhere the first one names the item.
    return {name: [item for item in values
                   if str(item.get(KINDS[name].key_fields[-1 if name == "section" else 0], "")).strip()]
            for name, values in items.items()}
