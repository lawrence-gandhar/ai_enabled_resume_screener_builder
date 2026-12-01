"""Keeps only what the CV's own text supports. The model never adds a fact."""

from app.modules.resume_builder.cv.grounding import highlight_supported
from app.modules.resume_builder.cv.schema import Education, Experience
from app.modules.resume_builder.matching.evidence import quote_found
from app.modules.resume_builder.people.schema import Certification, Extraction, Project, Section, Skill


class _Checker:
    """Checks values against one text and remembers what it refused."""

    def __init__(self, text: str) -> None:
        self._text = text
        self.unverified: list[str] = []

    def found(self, value: str) -> bool:
        return quote_found(value, self._text)

    def supported(self, value: str) -> bool:
        return self.found(value) or highlight_supported(value, self._text)

    def refuse(self, label: str, value: str) -> None:
        self.unverified.append(f"{label}: {value}")

    def exact(self, label: str, value: str) -> str:
        value = value.strip()
        if not value or self.found(value):
            return value
        self.refuse(label, value)
        return ""

    def prose(self, label: str, value: str) -> str:
        value = value.strip()
        if not value or self.supported(value):
            return value
        self.refuse(label, value)
        return ""

    def exact_each(self, label: str, values: list[str]) -> list[str]:
        return [kept for value in values if (kept := self.exact(label, value))]

    def prose_each(self, label: str, values: list[str]) -> list[str]:
        return [kept for value in values if (kept := self.prose(label, value))]

    def skill(self, item: Skill) -> Skill | None:
        name = self.exact("Skill", item.name)
        if not name:
            return None
        # A category is a grouping, not a claim: it is only kept if the CV uses it.
        category = item.category if self.found(item.category) else ""
        return Skill(name=name, category=category, years=self.exact("Years", item.years))

    def job(self, job: Experience) -> Experience | None:
        if not self.found(job.title) or (job.employer.strip() and not self.found(job.employer)):
            self.refuse("Experience", f"{job.title} at {job.employer}")
            return None
        return job.model_copy(update={
            "start": self.exact("Start date", job.start), "end": self.exact("End date", job.end),
            "highlights": self.prose_each("Highlight", job.highlights)})

    def education(self, item: Education) -> Education | None:
        if not self.found(item.qualification) or (item.institution.strip() and not self.found(item.institution)):
            self.refuse("Education", f"{item.qualification}, {item.institution}")
            return None
        return item.model_copy(update={"year": self.exact("Year", item.year)})

    def certification(self, item: Certification) -> Certification | None:
        name = self.exact("Certification", item.name)
        if not name:
            return None
        return Certification(name=name, issuer=self.exact("Issuer", item.issuer),
                             year=self.exact("Year", item.year))

    def project(self, item: Project) -> Project | None:
        name = self.exact("Project", item.name)
        if not name:
            return None
        return Project(name=name, description=self.prose("Project description", item.description),
                       highlights=self.prose_each("Highlight", item.highlights),
                       technologies=self.exact_each("Technology", item.technologies))

    def section(self, item: Section) -> Section | None:
        heading = self.exact("Section", item.heading)
        entries = self.prose_each(heading, item.entries) if heading else []
        return Section(heading=heading, entries=entries) if entries else None


def verify(found: Extraction, text: str) -> tuple[Extraction, list[str]]:
    check = _Checker(text)

    def kept(rule, items: list) -> list:
        return [result for item in items if (result := rule(item)) is not None]

    verified = Extraction(
        name=check.exact("Name", found.name), email=check.exact("Email", found.email).lower(),
        phone=check.exact("Phone", found.phone), location=check.exact("Location", found.location),
        links=check.exact_each("Link", found.links), headline=check.exact("Headline", found.headline),
        summary=check.prose("Summary", found.summary), skills=kept(check.skill, found.skills),
        experience=kept(check.job, found.experience), education=kept(check.education, found.education),
        certifications=kept(check.certification, found.certifications),
        projects=kept(check.project, found.projects), sections=kept(check.section, found.sections))
    return verified, list(dict.fromkeys(check.unverified))
