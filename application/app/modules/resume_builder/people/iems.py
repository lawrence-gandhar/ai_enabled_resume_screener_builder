"""Fetching a person's professional profile from IEMS, and turning it into profile rows.

IEMS is the company's own system. The API is read-only: GET with the person's official email and a bearer key.
Rows made from it are marked with the added_by text IEMS, so a CV rebuild leaves them alone and a later fetch
replaces them."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import httpx

SOURCE = "IEMS"
CONFIDENTIAL = "IEMS (confidential)"  # a previous employer: not for client-facing CVs without approval
PATH = "/api/v1/user-professional-profile"

SKILL_GROUPS = (("primary_skills", "Primary"), ("frameworks_and_libraries", "Frameworks and libraries"),
                ("programming_languages", "Languages"), ("databases", "Databases"),
                ("tools_and_technologies", "Tools"), ("platforms_and_cms", "Platforms and CMS"))


class IemsError(Exception):
    """Something went wrong asking IEMS; `code` names it for the user's message."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class Imported:
    """A profile read from IEMS: person fields, and rows by kind with the text they are shown with."""

    fields: dict[str, str] = field(default_factory=dict)
    items: dict[str, list[dict]] = field(default_factory=dict)
    confidential_employers: set[str] = field(default_factory=set)  # employer names of the previous jobs
    photo_url: str = ""  # a signed link, good for about 15 minutes: fetch it at once


class IemsClient:
    def __init__(self, base_url: str, api_key: str, *, timeout: float = 15,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._base, self._key, self._timeout, self._transport = base_url.strip().rstrip("/"), api_key.strip(), timeout, transport

    @property
    def configured(self) -> bool:
        return bool(self._base and self._key)

    async def profile(self, email: str) -> dict:
        if not self.configured:
            raise IemsError("iems_not_configured")
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
                reply = await client.get(f"{self._base}{PATH}", params={"email": email.strip()},
                                         headers={"Accept": "application/json", "Authorization": f"Bearer {self._key}"})
        except httpx.HTTPError:
            raise IemsError("iems_unavailable") from None
        if "application/json" not in reply.headers.get("content-type", ""):
            raise IemsError("iems_unavailable")  # a maintenance page answers 200 with HTML
        errors = {401: "iems_unauthorized", 404: "iems_not_found", 422: "iems_invalid", 429: "iems_rate_limited",
                  503: "iems_disabled"}
        if reply.status_code != 200:
            raise IemsError(errors.get(reply.status_code, "iems_unavailable"))
        body = reply.json()
        if not isinstance(body, dict) or body.get("success") is not True or not isinstance(body.get("data"), dict):
            raise IemsError("iems_unavailable")
        return body["data"]

    async def photo(self, url: str) -> bytes:
        """The picture behind a signed link. The link carries its own permission, so no key is sent."""
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport, follow_redirects=True) as client:
                reply = await client.get(url)
        except httpx.HTTPError:
            raise IemsError("iems_photo") from None
        data = reply.content
        if reply.status_code != 200 or len(data) > MAX_PHOTO_BYTES or not photo_type(data):
            raise IemsError("iems_photo")
        return data


MAX_PHOTO_BYTES = 5 * 1024 * 1024
PHOTO_TYPES = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"))


def photo_type(data: bytes) -> str:
    """The image type from the first bytes, or empty when it is not a JPEG, PNG or WebP picture."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return next((kind for magic, kind in PHOTO_TYPES if data.startswith(magic)), "")


def kept_copy(data: dict) -> dict:
    """The profile as IEMS sent it, to be kept whole. Only the photo link goes: it is signed and expires in minutes."""
    info = dict(data.get("personal_information") or {})
    if isinstance(info.get("profile_photo"), dict):
        info["profile_photo"] = {**info["profile_photo"], "url": None}
    return {**data, "personal_information": info}


def _text(value) -> str:
    return str(value).strip() if value not in (None, "") else ""


def _paragraphs(value) -> str:
    """Line breaks kept, the indentation IEMS leaves in the middle of the text removed."""
    return "\n".join(line.strip() for line in _text(value).replace("\\n", "\n").splitlines() if line.strip())


def _duration(months) -> str:
    months = int(months or 0)
    years, rest = divmod(months, 12)
    return " ".join(part for part in (f"{years} year{'s' if years != 1 else ''}" if years else "",
                                      f"{rest} month{'s' if rest != 1 else ''}" if rest else "") if part) or ""


def read(data: dict) -> Imported:
    """The IEMS data as profile fields and rows."""
    info = data.get("personal_information") or {}
    profile = data.get("profile") or {}
    jobs = data.get("professional_experience") or []
    current = next((job for job in jobs if job.get("is_current")), None) or data.get("current_role") or {}
    department = (info.get("department") or {}).get("name") or ""
    designation = _text(info.get("designation"))
    found = Imported()
    photo = info.get("profile_photo") or {}
    found.photo_url = _text(photo.get("url")) if photo.get("available") else ""
    found.fields = {name: value for name, value in {
        "name": _text(info.get("full_name")),
        "headline": " · ".join(v for v in (designation, department) if v),
        "summary": _paragraphs(data.get("professional_summary")),
        "location": _text(current.get("location")),
    }.items() if value}

    skills = []
    for key, label in SKILL_GROUPS:
        skills += [{"name": _text(name), "category": label, "years": ""} for name in (data.get("technical_skills") or {}).get(key) or []]
    for group in data.get("departments_and_technologies") or []:
        skills += [{"name": _text(tech.get("name")), "category": _text(group.get("department")), "years": ""}
                   for tech in group.get("technologies") or []]

    experience = []
    for job in jobs:
        experience.append({"title": _text(job.get("designation")), "employer": _text(job.get("company_name")),
                           "start": _text(job.get("start_date")),
                           "end": "Present" if job.get("is_current") else _text(job.get("end_date")),
                           "highlights": [_text(line) for line in job.get("responsibilities") or [] if _text(line)]})
        if job.get("confidential"):
            found.confidential_employers.add(_text(job.get("company_name")))

    certifications = [{"name": _text(c.get("name")), "issuer": _text(c.get("issued_by")),
                       "year": _text(c.get("issue_date"))} for c in data.get("certifications") or []]

    projects = []
    for project in data.get("projects") or []:
        dates = " to ".join(v for v in dict.fromkeys((_text(project.get("first_assigned")), _text(project.get("last_assigned")))) if v)
        roles = ", ".join(project.get("roles") or [])
        projects.append({"name": _text(project.get("name")), "description": _text(project.get("domain")),
                         "highlights": [v for v in (f"Role: {roles}" if roles else "", f"Assigned {dates}" if dates else "") if v],
                         "technologies": [_text(t) for t in project.get("project_technologies") or [] if _text(t)]})

    about = [("IEMS employee ID", _text(info.get("user_id"))), ("Total experience", _duration(info.get("total_experience_months"))),
             ("Profile completion", f"{profile.get('completion_percentage')}% ({str(profile.get('status') or '').replace('_', ' ')})"
              if profile.get("completion_percentage") is not None else ""),
             ("Department", department)]
    found.items = {"skill": skills, "experience": experience, "education": [], "certification": certifications,
                   "project": projects, "section": [{"heading": SOURCE, "entry": f"{label}: {value}"} for label, value in about if value]}
    return found


def label_of(added_by: str) -> str:
    return re.sub(r"\s*\(confidential\)$", "", added_by)
