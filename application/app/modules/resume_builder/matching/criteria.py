"""A requirement as the list of things to check."""


def criteria_of(requirement) -> list[dict]:
    found = [{"kind": "must", "text": text} for text in requirement.must_have]
    if requirement.min_years:
        # Worded without reference to the role, so that its saved answer means the same everywhere.
        found.append({"kind": "must", "text": f"At least {requirement.min_years} years of work experience"})
    return found + [{"kind": "nice", "text": text} for text in requirement.nice_to_have]
