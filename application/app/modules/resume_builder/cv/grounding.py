"""Removes anything in a generated CV that the source resume does not support."""

import re

from app.modules.resume_builder.cv.schema import CVContent, Education, Experience
from app.modules.resume_builder.matching.evidence import normalise, quote_found

# Share of a highlight's longer words that must appear in the source. Rephrasing is allowed.
MIN_OVERLAP = 0.7


def _numbers_supported(text: str, source: str) -> bool:
    return all(quote_found(number, source) if len(number) > 1 else number in source
               for number in re.findall(r"\d+", text))


def _highlight_supported(text: str, source: str) -> bool:
    words = [w for w in re.findall(r"[^\W\d_]{4,}", normalise(text))]
    known = set(re.findall(r"[^\W\d_]{4,}", normalise(source)))
    overlap = sum(w in known for w in words) / len(words) if words else 0
    return _numbers_supported(text, source) and overlap >= MIN_OVERLAP


def ground(content: CVContent, source: str) -> tuple[CVContent, list[str]]:
    removed: list[str] = []

    def keep(label: str, value: str) -> str:
        if not value or quote_found(value, source):
            return value
        removed.append(f"{label}: {value}")
        return ""

    def keep_each(label: str, values: list[str]) -> list[str]:
        return [value for value in values if keep(label, value)]

    summary = content.summary
    if summary and not _numbers_supported(summary, source):
        removed.append(f"Summary (unsupported figures): {summary}")
        summary = ""

    jobs: list[Experience] = []
    for job in content.experience:
        if not (job.title and job.employer and quote_found(job.title, source) and quote_found(job.employer, source)):
            removed.append(f"Experience: {job.title} at {job.employer}")
            continue
        highlights = []
        for line in job.highlights:
            if _highlight_supported(line, source):
                highlights.append(line)
            else:
                removed.append(f"Highlight: {line}")
        jobs.append(job.model_copy(update={
            "start": keep("Start date", job.start), "end": keep("End date", job.end), "highlights": highlights}))

    education: list[Education] = []
    for item in content.education:
        if not (item.qualification and quote_found(item.qualification, source)
                and (not item.institution or quote_found(item.institution, source))):
            removed.append(f"Education: {item.qualification}, {item.institution}")
            continue
        education.append(item.model_copy(update={"year": keep("Year", item.year)}))

    grounded = CVContent(
        headline=keep("Headline", content.headline), summary=summary, skills=keep_each("Skill", content.skills),
        experience=jobs, education=education, certifications=keep_each("Certification", content.certifications))
    return grounded, removed
