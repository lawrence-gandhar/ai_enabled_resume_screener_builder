"""saved answers, ratings and the pass score; match runs are removed"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"


def _text(name: str, length: int) -> sa.Column:
    return sa.Column(name, sa.String(length), nullable=False)


def _number(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), nullable=False)


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def _owner(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], ondelete="CASCADE",
                                   name=f"fk_{table}_{column}")


def _table(name: str, *items, indexed: tuple[str, ...] = ()) -> None:
    op.create_table(name, sa.Column("id", sa.String(32), nullable=False), *items,
                    sa.PrimaryKeyConstraint("id", name=f"pk_{name}"))
    for column in indexed:
        op.create_index(f"ix_{name}_{column}", name, [column])


def _match_tables() -> None:
    """The first version's runs and results, as migration 0003 made them."""
    _table("match_run", _text("requirement_id", 32), _text("status", 20), _text("error_code", 50), _number("total"),
           _number("done"), sa.Column("criteria", sa.JSON(), nullable=False), _time("created_at"),
           _time("updated_at"), _owner("match_run", "requirement_id", "requirement"), indexed=("requirement_id",))
    _table("match_result", _text("run_id", 32), _text("resume_id", 32),
           sa.Column("similarity", sa.Float(), nullable=False), sa.Column("assessed", sa.Boolean(), nullable=False),
           sa.Column("score", sa.Integer(), nullable=True), sa.Column("verdicts", sa.JSON(), nullable=False),
           _text("error_code", 50), _owner("match_result", "run_id", "match_run"),
           _owner("match_result", "resume_id", "resume"), indexed=("run_id", "resume_id"))


def upgrade() -> None:
    # Old verdicts were judged on the raw text; ratings replace them.
    for name in ("match_result", "match_run"):
        op.drop_table(name)
    with op.batch_alter_table("requirement") as requirement:
        requirement.add_column(sa.Column("pass_score", sa.Integer(), nullable=False, server_default="7"))
    _table("criterion_answer", _text("resume_id", 32), _text("key", 64), sa.Column("text", sa.Text(), nullable=False),
           _text("verdict", 20), sa.Column("quote", sa.Text(), nullable=False), _time("created_at"),
           _owner("criterion_answer", "resume_id", "resume"),
           sa.UniqueConstraint("resume_id", "key", name="uq_criterion_answer_pair"), indexed=("resume_id",))
    _table("rating", _text("requirement_id", 32), _text("person_id", 32),
           sa.Column("resume_id", sa.String(32), nullable=True), _number("score"), _number("met"),
           _number("unchecked"), _owner("rating", "requirement_id", "requirement"),
           _owner("rating", "person_id", "person"), _owner("rating", "resume_id", "resume"),
           indexed=("requirement_id", "person_id", "resume_id"))
    _table("rating_state", _text("status", 20), _text("error_code", 50), _time("created_at"), _time("updated_at"),
           _owner("rating_state", "id", "resume"))


def downgrade() -> None:
    _match_tables()
    for name in ("rating_state", "rating", "criterion_answer"):
        op.drop_table(name)
    with op.batch_alter_table("requirement") as requirement:
        requirement.drop_column("pass_score")
