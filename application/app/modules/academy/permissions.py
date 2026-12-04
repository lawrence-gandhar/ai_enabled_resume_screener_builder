from enum import StrEnum


class Permission(StrEnum):
    USE_ACADEMY = "use_academy"  # staff and the Admin
    MANAGE_ACADEMY = "manage_academy"  # the Admin only
