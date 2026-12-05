"""The course statuses every installation starts with: key, label, tone, sort, in_catalog, author_can_edit, is_initial,
awaiting_review."""

SEED_STATUSES = (
    ("draft", "Draft", "neutral", 10, False, True, True, False),
    ("submitted", "Submitted", "warning", 20, False, False, False, True),
    ("in_review", "In review", "warning", 30, False, False, False, True),
    ("changes_requested", "Changes requested", "danger", 40, False, True, False, False),
    ("on_hold", "On hold", "neutral", 50, False, False, False, False),
    ("approved", "Approved", "success", 60, True, True, False, False),
    ("unpublished", "Unpublished", "neutral", 70, False, True, False, False),
)

# action, label, from_key, to_key, role, needs_feedback, sort: the moves between statuses and who may make them.
SEED_TRANSITIONS = (
    ("submit", "Submit for review", "draft", "submitted", "author", False, 10),
    ("submit", "Submit for review", "changes_requested", "submitted", "author", False, 20),
    ("submit", "Submit for review", "unpublished", "submitted", "author", False, 30),
    ("withdraw", "Withdraw", "submitted", "draft", "author", False, 40),
    ("start_review", "Start review", "submitted", "in_review", "reviewer", False, 50),
    ("approve", "Approve", "submitted", "approved", "reviewer", False, 60),
    ("approve", "Approve", "in_review", "approved", "reviewer", False, 70),
    ("request_changes", "Request changes", "submitted", "changes_requested", "reviewer", True, 80),
    ("request_changes", "Request changes", "in_review", "changes_requested", "reviewer", True, 90),
    ("hold", "Put on hold", "submitted", "on_hold", "reviewer", True, 100),
    ("hold", "Put on hold", "in_review", "on_hold", "reviewer", True, 110),
    ("hold", "Put on hold", "approved", "on_hold", "admin", True, 120),
    ("resume_review", "Resume review", "on_hold", "in_review", "reviewer", False, 130),
    ("unpublish", "Unpublish", "approved", "unpublished", "admin", True, 140),
    ("republish", "Republish", "unpublished", "approved", "admin", False, 150),
)
