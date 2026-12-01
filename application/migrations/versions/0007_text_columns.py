"""string columns become TEXT, without length limits"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"

# Per table: required columns, then columns that may be empty, each as name:old-length.
COLUMNS = {
    "audit_event": (
        "actor:150 action:100 target:200 outcome:20 request_id:64",
        ""),
    "criterion_answer": (
        "id:32 resume_id:32 key:64 verdict:20",
        ""),
    "database_connection": (
        "id:32 name:100 name_key:200 engine:30 host:253 database:128 username:128 password_key_id:50 "
        "tls_mode:20 status:20 server_version:100 last_error_code:50",
        ""),
    "person": (
        "id:32 name:150 phone:50 location:150 headline:200",
        "email:200"),
    "person_certification": (
        "id:32 person_id:32 origin:2 key:500 replaces:500 added_by:150 name:250 issuer:200 year:50",
        "resume_id:32"),
    "person_education": (
        "id:32 person_id:32 origin:2 key:500 replaces:500 added_by:150 qualification:250 institution:250 "
        "year:50",
        "resume_id:32"),
    "person_experience": (
        "id:32 person_id:32 origin:2 key:500 replaces:500 added_by:150 title:200 employer:200 start:50 "
        "end:50",
        "resume_id:32"),
    "person_project": (
        "id:32 person_id:32 origin:2 key:500 replaces:500 added_by:150 name:250",
        "resume_id:32"),
    "person_section": (
        "id:32 person_id:32 origin:2 key:500 replaces:500 added_by:150 heading:150",
        "resume_id:32"),
    "person_skill": (
        "id:32 person_id:32 origin:2 key:500 replaces:500 added_by:150 name:200 category:100 years:20",
        "resume_id:32"),
    "rating": (
        "id:32 requirement_id:32 person_id:32",
        "resume_id:32"),
    "rating_state": (
        "id:32 requirement_id:32 resume_id:32 status:20 error_code:50",
        ""),
    "requirement": (
        "id:32 title:150",
        ""),
    "resume": (
        "id:32 filename:200 sha256:64 status:20 error_code:50 candidate_name:150 candidate_email:200",
        "person_id:32"),
    "resume_chunk": (
        "id:32 resume_id:32 model:100",
        ""),
    "tailored_cv": (
        "id:32 requirement_id:32 resume_id:32 status:20 error_code:50",
        ""),
}


def _alter(to_text: bool) -> None:
    for table, groups in COLUMNS.items():
        with op.batch_alter_table(table) as batch:
            for nullable, group in enumerate(groups):
                for item in group.split():
                    name, length = item.split(":")
                    old, new = sa.String(int(length)), sa.Text()
                    batch.alter_column(name, existing_type=old if to_text else new, type_=new if to_text else old,
                                       existing_nullable=bool(nullable))


def upgrade() -> None:
    _alter(to_text=True)


def downgrade() -> None:
    """Fails on PostgreSQL if a value has grown longer than its old column."""
    _alter(to_text=False)
