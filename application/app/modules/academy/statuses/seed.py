"""The course statuses every installation starts with: key, label, tone, sort, in_catalog, author_can_edit, is_initial."""

SEED_STATUSES = (
    ("draft", "Draft", "neutral", 10, False, True, True),
    ("submitted", "Submitted", "warning", 20, False, False, False),
    ("in_review", "In review", "warning", 30, False, False, False),
    ("changes_requested", "Changes requested", "danger", 40, False, True, False),
    ("on_hold", "On hold", "neutral", 50, False, False, False),
    ("approved", "Approved", "success", 60, True, True, False),
    ("unpublished", "Unpublished", "neutral", 70, False, True, False),
)
