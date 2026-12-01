"""A CV's stored reading as the text the model judges."""

from app.modules.resume_builder.matching.redaction import redact
from app.modules.resume_builder.people.schema import Extraction


def _joined(*values: str, separator: str = ", ") -> str:
    return separator.join(value.strip() for value in values if value.strip())


def _lines(found: Extraction):
    yield found.headline
    yield found.summary
    for skill in found.skills:
        years = f" ({skill.years})" if skill.years else ""
        yield f"Skill: {skill.name}{years}"
    for job in found.experience:
        dates = _joined(job.start, job.end, separator=" to ")
        yield f"Experience: {_joined(job.title, job.employer, dates)}"
        yield from job.highlights
    for item in found.education:
        yield f"Education: {_joined(item.qualification, item.institution, item.year)}"
    for item in found.certifications:
        yield f"Certification: {_joined(item.name, item.issuer, item.year)}"
    for project in found.projects:
        yield f"Project: {project.name}"
        yield project.description
        yield from project.highlights
        if project.technologies:
            yield f"Technologies: {_joined(*project.technologies)}"
    for section in found.sections:
        for entry in section.entries:
            yield f"{section.heading}: {entry}"


def render(found: Extraction, name: str) -> str:
    """One fact per line, without contact details or the person's name."""
    return redact("\n".join(line.strip() for line in _lines(found) if line.strip()), name)
