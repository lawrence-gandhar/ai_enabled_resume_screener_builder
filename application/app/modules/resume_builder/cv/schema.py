from pydantic import BaseModel, Field


class Experience(BaseModel):
    title: str = ""
    employer: str = ""
    start: str = ""
    end: str = ""
    highlights: list[str] = Field(default_factory=list)


class Education(BaseModel):
    qualification: str = ""
    institution: str = ""
    year: str = ""


class CVContent(BaseModel):
    headline: str = ""
    summary: str = ""
    skills: list[str] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
