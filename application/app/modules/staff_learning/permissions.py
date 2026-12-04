from enum import StrEnum


class Permission(StrEnum):
    USE_LEARNING = "use_learning"  # staff and the Admin
    MANAGE_LEARNING = "manage_learning"  # the Admin only
