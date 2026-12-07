"""The staff dashboard as data for the shared components."""

from ui_kit import ProgressCard, Tile

from app.modules.staff_learning.progress.service import RequirementProgress, Summary

RESULTS = "/staff/results"


def rating(tenths: int | None) -> str:
    return "—" if tenths is None else f"{tenths / 10:.1f}"


def tiles(summary: Summary) -> list[Tile]:
    return [Tile("Tests taken", str(summary.tests_taken), "la-poll"),
            Tile("Tests passed", str(summary.passed), "la-trophy", "success" if summary.passed else "neutral"),
            Tile("Average rating", rating(summary.average_tenths), "la-chart-line"),
            Tile("Best rating", rating(summary.best_tenths), "la-star")]


def cards(progress: list[RequirementProgress]) -> list[ProgressCard]:
    return [ProgressCard(p.title, p.attempts, rating(p.latest.rating_tenths), rating(p.best.rating_tenths),
                         [tenths for _, tenths in p.trend], RESULTS) for p in progress]
