"""The Staff Learning section of the Admin dashboard."""

from datetime import datetime

from ui_kit import Column, Table, Tile

from app.module import DashboardSection, ExamGateway, Panel
from app.modules.staff_learning.presenters.dashboard import rating
from app.modules.staff_learning.progress.service import ProgressService


async def section(progress: ProgressService, exams: ExamGateway, now: datetime) -> DashboardSection:
    staff = await exams.staff_members()
    summaries = [await progress.summary(pid) for pid, _ in staff]
    taken, passed = sum(s.tests_taken for s in summaries), sum(s.passed for s in summaries)
    monthly = await progress.organisation_monthly()
    this_month = dict(monthly).get(f"{now:%Y-%m}")
    table = Table("staff-monthly", [Column("month", "Month"), Column("average", "Average rating")],
                  [{"month": month, "average": rating(tenths)} for month, tenths in monthly],
                  "No finished staff tests yet.")  # shown only once there is data, like the other sections
    return DashboardSection("Staff Learning", [
        Tile("Staff members", str(len(staff)), "la-user-tie"),
        Tile("Staff tests taken", str(taken), "la-poll"),
        Tile("Staff passed", str(passed), "la-trophy", "success" if passed else "neutral"),
        Tile("Average rating this month", "—" if this_month is None else f"{rating(this_month)} / 10", "la-chart-line"),
    ], [Panel("Staff average rating by month", table, "Staff progress", "/learning/staff")] if monthly else [])
