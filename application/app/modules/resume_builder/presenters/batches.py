"""A batch as data for the shared batch status component."""

from ai_kit.graph.runner import FINISHED, BatchRunner
from ui_kit import BatchProgress

from app.modules.resume_builder.batches.models import AnalysisBatch

VERB = {"analyze": "Analyzing", "rate": "Rating"}


def batch_progress(batch: AnalysisBatch | None, back: str) -> BatchProgress | None:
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
                         can_pause=running and not pausing, can_resume=BatchRunner.can_resume(batch), can_retry=can_retry)
