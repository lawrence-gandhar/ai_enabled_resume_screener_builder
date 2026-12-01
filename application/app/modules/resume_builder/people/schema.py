"""Everything that can be read from one CV."""

from pydantic import BaseModel, Field

from app.modules.resume_builder.cv.schema import Education, Experience


class Skill(BaseModel):
    name: str = ""
    category: str = ""
    years: str = ""


class Certification(BaseModel):
    name: str = ""
    issuer: str = ""
    year: str = ""


class Project(BaseModel):
    name: str = ""
    description: str = ""
    highlights: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)


class Section(BaseModel):
    """Anything else the CV states, under its own heading."""

    heading: str = ""
    entries: list[str] = Field(default_factory=list)


class Extraction(BaseModel):
    name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    links: list[str] = Field(default_factory=list)
    headline: str = ""
    summary: str = ""
    skills: list[Skill] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    sections: list[Section] = Field(default_factory=list)
