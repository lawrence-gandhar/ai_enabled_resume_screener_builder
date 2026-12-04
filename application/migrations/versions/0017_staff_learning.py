"""staff learning: domains, their tests and visible documents"""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    op.create_table("staff_domain", _text("id"), _text("name"), _text("description"), _time("created_at"),
                    _time("updated_at"), sa.PrimaryKeyConstraint("id", name="pk_staff_domain"),
                    sa.UniqueConstraint("name", name="uq_staff_domain_name"))
    op.create_table("staff_domain_test", _text("id"), _text("domain_id"), _text("requirement_id"),
                    sa.ForeignKeyConstraint(["domain_id"], ["staff_domain.id"],
                                            name="fk_staff_domain_test_domain_id_staff_domain", ondelete="CASCADE"),
                    sa.PrimaryKeyConstraint("id", name="pk_staff_domain_test"),
                    sa.UniqueConstraint("domain_id", "requirement_id", name="uq_staff_domain_test_pair"))
    op.create_index("ix_staff_domain_test_domain_id", "staff_domain_test", ["domain_id"])
    op.create_index("ix_staff_domain_test_requirement_id", "staff_domain_test", ["requirement_id"])
    op.create_table("staff_document_visible", _text("id"), _text("document_id"), _time("created_at"),
                    sa.PrimaryKeyConstraint("id", name="pk_staff_document_visible"),
                    sa.UniqueConstraint("document_id", name="uq_staff_document_visible_document_id"))


def downgrade() -> None:
    op.drop_table("staff_document_visible")
    op.drop_index("ix_staff_domain_test_requirement_id", table_name="staff_domain_test")
    op.drop_index("ix_staff_domain_test_domain_id", table_name="staff_domain_test")
    op.drop_table("staff_domain_test")
    op.drop_table("staff_domain")
