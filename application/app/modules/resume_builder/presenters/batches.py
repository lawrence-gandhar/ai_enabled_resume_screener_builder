"""A batch as data for the shared batch status component."""

from datetime import UTC, datetime

from ai_kit.graph.runner import FINISHED, BatchRunner
from ai_kit.jobs import STALE_AFTER
from ai_kit.graph.retry import TRANSIENT
from ui_kit import Badge, BatchProgress, Column, Stacked, Table

from app.modules.resume_builder.batches.models import AnalysisBatch, BatchItem
from app.modules.resume_builder.errors import message

VERB = {"analyze": "Analyzing", "rate": "Rating"}
STEP = {"begin": "Starting", "read_pdf": "Reading the PDF", "extract": "Reading the CV with the model",
        "embed": "Indexing the text", "resolve_profile": "Matching to a person", "rate": "Rating against the requirement"}
STATE = {"waiting": Badge("Waiting"), "running": Badge("Working", "warning"), "retrying": Badge("Retrying", "warning"),
         "paused": Badge("Paused"), "done": Badge("Done", "success"), "failed": Badge("Failed", "danger"),
         "skipped": Badge("Skipped")}
STALLED = Badge("Stalled", "danger")
AT_WORK = ("running", "retrying")


def _seconds_since(moment: datetime | None) -> float | None:
    if moment is None:
        return None
    moment = moment if moment.tzinfo else moment.replace(tzinfo=UTC)
    return (datetime.now(UTC) - moment).total_seconds()


def _how_long(moment: datetime | None) -> str:
    seconds = _seconds_since(moment)
    if seconds is None:
        return ""
    return f"{int(seconds)}s" if seconds < 60 else f"{int(seconds // 60)}m {int(seconds % 60)}s"


def _badge(item: BatchItem) -> Badge:
    silent = _seconds_since(item.updated_at)
    return STALLED if item.state in AT_WORK and silent is not None and silent > STALE_AFTER.total_seconds() \
        else STATE.get(item.state, Badge(item.state))


def _doing(item: BatchItem) -> str:
    step = STEP.get(item.step, item.step)
    if item.state == "retrying":
        return f"{step} · attempt {item.attempt} of {TRANSIENT.max_attempts}"
    if item.state == "failed":
        return message(item.error_code) if item.error_code else "Gave up"
    if item.state == "running" and item.detail:
        return f"{step} · {item.detail}"
    return step if item.state in ("running", "paused") else ""


def activity_table(items: list[tuple[BatchItem, str]]) -> Table | None:
    """One row per CV worth watching: where it is, what the worker is doing, and for how long."""
    if not items:
        return None
    rows = [{"cv": name, "state": _badge(item), "doing": _doing(item),
             "time": _how_long(item.started_at) if item.state in AT_WORK else ""} for item, name in items]
    columns = [Column("cv", "CV"), Column("state", "State"), Column("doing", "Doing"), Column("time", "On this step")]
    return Table("batch-activity", columns, rows)


def batch_progress(batch: AnalysisBatch | None, back: str,
                   activity: list[tuple[BatchItem, str]] = ()) -> BatchProgress | None:
    """Shown while a batch is unfinished, and after it when some CVs failed; hidden once everything is done."""
    if batch is None:
        return None
    running = batch.status in ("pending", "processing")
    can_retry = batch.status in FINISHED and batch.failed > 0
    if not (running or batch.status == "paused" or can_retry):
        return None
    cvs = f"{batch.total} CV{'s' if batch.total != 1 else ''}"
    pausing = running and batch.paused
    label = ("Pausing after the current steps" if pausing else f"{VERB[batch.kind]} {cvs}" if running
             else "Paused" if batch.status == "paused"
             else "Finished with failures" if batch.status == "partial" else "Failed")
    return BatchProgress(label, batch.done, batch.failed, batch.total, batch.id, back, running=running,
                         can_pause=running and not pausing, can_resume=BatchRunner.can_resume(batch), can_retry=can_retry,
                         activity=activity_table(list(activity)), more=max(batch.total - len(activity), 0))
