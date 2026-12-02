from datetime import UTC, datetime, timedelta

from app.modules.resume_builder.batches.models import BatchItem
from app.modules.resume_builder.presenters.batches import activity_table, batch_progress
from app.modules.resume_builder.batches.models import AnalysisBatch


def item(state, step="", attempt=1, code="", started=None, updated=None):
    return BatchItem(batch_id="b", resume_id="r", state=state, step=step, attempt=attempt, error_code=code,
                     started_at=started, updated_at=updated or datetime.now(UTC))


def only_row(entry):
    return activity_table([(entry, "Ann")]).rows[0]


def test_no_items_means_no_table():
    assert activity_table([]) is None


def test_a_running_cv_shows_the_step_in_plain_words_and_how_long():
    row = only_row(item("running", "read_pdf", started=datetime.now(UTC) - timedelta(seconds=75)))
    assert (row["cv"], row["state"].label, row["doing"]) == ("Ann", "Working", "Reading the PDF")
    assert row["time"].startswith("1m")


def test_a_retry_says_which_attempt_it_is_on():
    assert "attempt 2 of 3" in only_row(item("retrying", "extract", attempt=2, started=datetime.now(UTC)))["doing"]


def test_a_failed_cv_shows_its_reason_and_no_timer():
    row = only_row(item("failed", "rate", code="model_timeout", started=datetime.now(UTC)))
    assert row["state"].tone == "danger" and row["doing"] and row["time"] == ""


def test_a_cv_silent_for_too_long_is_stalled():
    old = datetime.now(UTC) - timedelta(hours=2)
    assert only_row(item("running", "embed", started=old, updated=old))["state"].label == "Stalled"


def test_a_paused_cv_shows_where_it_stopped():
    row = only_row(item("paused", "embed"))
    assert row["state"].label == "Paused" and row["doing"] == "Indexing the text"


def test_progress_counts_the_cvs_not_listed():
    batch = AnalysisBatch(id="b", kind="rate", resume_ids=list("abcdefghij"), status="processing", paused=False,
                          done=0, failed=0, updated_at=datetime.now(UTC))
    progress = batch_progress(batch, "/x", [(item("running", "rate"), "Ann")] * 3)
    assert progress.more == 7 and progress.activity is not None


def test_a_running_cv_shows_its_detail():
    entry = item("running", "rate", started=datetime.now(UTC))
    entry.detail = "judging part 2 of 3"
    assert only_row(entry)["doing"] == "Rating against the requirement · judging part 2 of 3"
