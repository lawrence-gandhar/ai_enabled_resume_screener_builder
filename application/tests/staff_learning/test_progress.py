from datetime import datetime

from tests.staff_learning.conftest import attempt


def test_summary_counts_finished_attempts_only(run):
    async def scenario(s):
        s.gateway.by_participant["p"] = [
            attempt("a", 80, datetime(2026, 1, 3), number=1), attempt("a", 40, datetime(2026, 1, 4), passed=False, number=2),
            attempt("b", None, datetime(2026, 1, 5), status="open")]
        summary = await s.progress.summary("p")
        assert (summary.tests_taken, summary.passed, summary.average_tenths, summary.best_tenths) == (2, 1, 60, 80)
        empty = await s.progress.summary("nobody")
        assert (empty.tests_taken, empty.passed, empty.average_tenths, empty.best_tenths) == (0, 0, None, None)

    run(scenario)


def test_average_rounds_half_up_in_tenths(run):
    async def scenario(s):
        s.gateway.by_participant["p"] = [attempt("a", 75, number=1), attempt("a", 70, number=2)]
        assert (await s.progress.summary("p")).average_tenths == 73  # 72.5 rounds up

    run(scenario)


def test_best_is_not_lowered_by_a_worse_retake(run):
    async def scenario(s):
        s.gateway.by_participant["p"] = [
            attempt("a", 50, datetime(2026, 2, 2), number=2), attempt("a", 90, datetime(2026, 2, 1), number=1)]
        (progress,) = await s.progress.by_requirement("p")
        assert progress.best.rating_tenths == 90 and progress.latest.rating_tenths == 50
        assert (await s.progress.summary("p")).best_tenths == 90

    run(scenario)


def test_latest_and_trend_in_date_order(run):
    async def scenario(s):
        s.gateway.by_participant["p"] = [
            attempt("a", 60, datetime(2026, 3, 1), number=3), attempt("a", 20, datetime(2026, 1, 1), number=1),
            attempt("a", 40, datetime(2026, 2, 1), number=2)]
        (progress,) = await s.progress.by_requirement("p")
        assert progress.trend == [(datetime(2026, 1, 1), 20), (datetime(2026, 2, 1), 40), (datetime(2026, 3, 1), 60)]
        assert progress.latest.number == 3 and progress.attempts == 3

    run(scenario)


def test_progress_is_one_card_per_requirement_titled_with_it(run):
    async def scenario(s):
        s.gateway.by_participant["p"] = [attempt("a", 70), attempt("b", 50, number=1), attempt("a", 90, number=2)]
        found = {r.requirement_id: (r.title, r.attempts) for r in await s.progress.by_requirement("p")}
        assert found == {"a": ("Role a", 2), "b": ("Role b", 1)}

    run(scenario)


def test_requirement_without_attempts_is_omitted(run):
    async def scenario(s):
        s.gateway.by_participant["p"] = [attempt("b", None, status="open"), attempt("c", 70)]
        assert [r.requirement_id for r in await s.progress.by_requirement("p")] == ["c"]

    run(scenario)


def test_a_deleted_requirement_shows_no_progress(run):
    async def scenario(s):
        s.gateway.by_participant["p"] = [attempt("a", 70), attempt("gone", 80)]
        assert [r.requirement_id for r in await s.progress.by_requirement("p")] == ["a"]

    run(scenario)


def test_growth_is_latest_minus_first_and_none_below_two_attempts(run):
    async def scenario(s):
        none = await s.progress.growth("p")
        assert (none.first_tenths, none.latest_tenths, none.change_tenths, none.monthly) == (None, None, None, [])
        s.gateway.by_participant["p"] = [attempt("a", 50, datetime(2026, 1, 1))]
        one = await s.progress.growth("p")
        assert (one.first_tenths, one.latest_tenths, one.change_tenths) == (50, 50, None)
        s.gateway.by_participant["p"] = [attempt("a", 80, datetime(2026, 3, 1), number=2), attempt("a", 50, datetime(2026, 1, 1))]
        two = await s.progress.growth("p")
        assert (two.first_tenths, two.latest_tenths, two.change_tenths) == (50, 80, 30)

    run(scenario)


def test_monthly_average_groups_by_month_and_ignores_open_attempts(run):
    async def scenario(s):
        s.gateway.by_participant["p"] = [
            attempt("a", 70, datetime(2026, 2, 20), number=3), attempt("a", 60, datetime(2026, 1, 5), number=1),
            attempt("a", 75, datetime(2026, 1, 9), number=2), attempt("b", None, datetime(2026, 1, 9), status="open")]
        assert (await s.progress.growth("p")).monthly == [("2026-01", 68), ("2026-02", 70)]

    run(scenario)


def test_organisation_monthly_covers_all_staff(run):
    async def scenario(s):
        s.gateway.staff = [("p", "Pat"), ("q", "Quinn")]
        s.gateway.by_participant["p"] = [attempt("a", 60, datetime(2026, 1, 5))]
        s.gateway.by_participant["q"] = [attempt("a", 80, datetime(2026, 1, 6)), attempt("a", 90, datetime(2026, 2, 6), number=2)]
        assert await s.progress.organisation_monthly() == [("2026-01", 70), ("2026-02", 90)]

    run(scenario)
