"""database connection table"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.create_table(
        "database_connection",
        sa.Column("id", sa.String(32), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("name_key", sa.String(200), nullable=False),
        sa.Column("engine", sa.String(30), nullable=False),
        sa.Column("host", sa.String(253), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False),
        sa.Column("database", sa.String(128), nullable=False),
        sa.Column("username", sa.String(128), nullable=False),
        sa.Column("password_token", sa.Text(), nullable=False),
        sa.Column("password_key_id", sa.String(50), nullable=False),
        sa.Column("tls_mode", sa.String(20), nullable=False),
        sa.Column("ca_certificate", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("server_version", sa.String(100), nullable=False),
        sa.Column("last_error_code", sa.String(50), nullable=False),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_database_connection"),
        sa.UniqueConstraint("name_key", name="uq_database_connection_name_key"),
    )


def downgrade() -> None:
    op.drop_table("database_connection")
