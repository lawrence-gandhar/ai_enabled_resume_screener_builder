"""resume builder tables"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "0003"
down_revision = "0002"


def _id() -> sa.Column:
    return sa.Column("id", sa.String(32), nullable=False)


def _owner(name: str, table: str) -> tuple:
    return (sa.Column(name, sa.String(32), nullable=False),
            sa.ForeignKeyConstraint([name], [f"{table}.id"], ondelete="CASCADE"))


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def _text(name: str, length: int) -> sa.Column:
    return sa.Column(name, sa.String(length), nullable=False)


def _table(name: str, *items) -> None:
    columns, constraints = [], []
    for item in items:
        for part in item if isinstance(item, tuple) else (item,):
            (columns if isinstance(part, sa.Column) else constraints).append(part)
    op.create_table(name, _id(), *columns, sa.PrimaryKeyConstraint("id", name=f"pk_{name}"), *constraints)
    for column in columns:
        if column.name.endswith("_id"):
            op.create_index(f"ix_{name}_{column.name}", name, [column.name])


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    _table("resume", _text("filename", 200), _text("sha256", 64), sa.Column("size", sa.Integer(), nullable=False),
           _text("status", 20), _text("error_code", 50), _text("candidate_name", 150), _text("candidate_email", 200),
           sa.Column("text", sa.Text(), nullable=False), sa.Column("page_count", sa.Integer(), nullable=False),
           _time("created_at"), _time("updated_at"), sa.UniqueConstraint("sha256", name="uq_resume_sha256"))
    _table("resume_chunk", _owner("resume_id", "resume"), sa.Column("position", sa.Integer(), nullable=False),
           sa.Column("content", sa.Text(), nullable=False), _text("model", 100),
           sa.Column("embedding", Vector(768), nullable=True))
    _table("requirement", _text("title", 150), sa.Column("description", sa.Text(), nullable=False),
           sa.Column("must_have", sa.JSON(), nullable=False), sa.Column("nice_to_have", sa.JSON(), nullable=False),
           sa.Column("min_years", sa.Integer(), nullable=True), _time("created_at"), _time("updated_at"))
    _table("match_run", _owner("requirement_id", "requirement"), _text("status", 20), _text("error_code", 50),
           sa.Column("total", sa.Integer(), nullable=False), sa.Column("done", sa.Integer(), nullable=False),
           sa.Column("criteria", sa.JSON(), nullable=False), _time("created_at"), _time("updated_at"))
    _table("match_result", _owner("run_id", "match_run"), _owner("resume_id", "resume"),
           sa.Column("similarity", sa.Float(), nullable=False), sa.Column("assessed", sa.Boolean(), nullable=False),
           sa.Column("score", sa.Integer(), nullable=True), sa.Column("verdicts", sa.JSON(), nullable=False),
           _text("error_code", 50))
    _table("tailored_cv", _owner("requirement_id", "requirement"), _owner("resume_id", "resume"),
           _text("status", 20), _text("error_code", 50), sa.Column("content", sa.JSON(), nullable=True),
           sa.Column("removed", sa.JSON(), nullable=False), _time("created_at"), _time("updated_at"),
           sa.UniqueConstraint("requirement_id", "resume_id", name="uq_tailored_cv_pair"))


def downgrade() -> None:
    for name in ("tailored_cv", "match_result", "match_run", "requirement", "resume_chunk", "resume"):
        op.drop_table(name)
