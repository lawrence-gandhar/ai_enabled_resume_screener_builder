from enum import StrEnum

from service_kit.permissions import VIEW_AUDIT


class Permission(StrEnum):
    MANAGE_RESUMES = "manage_resumes"
    MANAGE_REQUIREMENTS = "manage_requirements"
    RUN_MATCHES = "run_matches"
    GENERATE_CVS = "generate_cvs"
    VIEW_AUDIT = VIEW_AUDIT
