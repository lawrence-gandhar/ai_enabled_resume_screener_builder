"""The Admin dashboard's Staff Learning tiles: a section with no heading, read as part of the Academy."""

from datetime import datetime

from app.modules.staff_learning.presenters.overview import section
from tests.staff_learning.conftest import attempt

NOW = datetime(2026, 12, 4, 9, 0)


def values(built):
    return {t.label: t.value for t in built.tiles}


def test_the_section_counts_staff_tests_passes_and_this_months_average(run):
    async def scenario(s):
        s.gateway.staff = [("p1", "Sam"), ("p2", "Ben"), ("p3", "Eve")]
        s.gateway.by_participant = {
            "p1": [attempt("a", 80, datetime(2026, 11, 3), number=1), attempt("a", 60, datetime(2026, 12, 2), number=2, passed=False)],
            "p2": [attempt("a", 70, datetime(2026, 12, 3))],
        }
        return await section(s.progress, s.gateway, NOW)

    built = run(scenario)
    assert built.title == ""
    assert values(built) == {"Staff members": "3", "Staff tests taken": "3", "Staff passed": "2",
                             "Average rating this month": "6.5 / 10"}
    rows = built.panels[0].table.rows
    assert [(r["month"], r["average"]) for r in rows] == [("2026-11", "8.0"), ("2026-12", "6.5")]


def test_the_section_without_data_shows_empty_states(run):
    async def scenario(s):
        return await section(s.progress, s.gateway, NOW)

    built = run(scenario)
    assert values(built) == {"Staff members": "0", "Staff tests taken": "0", "Staff passed": "0",
                             "Average rating this month": "—"}
    assert built.panels == []  # no empty box on the dashboard; the tile shows the dash


def test_no_finished_test_this_month_is_an_empty_average(run):
    async def scenario(s):
        s.gateway.staff = [("p1", "Sam")]
        s.gateway.by_participant = {"p1": [attempt("a", 80, datetime(2026, 11, 3))]}
        return await section(s.progress, s.gateway, NOW)

    assert values(run(scenario))["Average rating this month"] == "—"
