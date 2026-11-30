"""Permissions of Data Management."""

from enum import StrEnum

from service_kit.permissions import VIEW_AUDIT, Actor, AdminOnlyChecker

__all__ = ["Actor", "AdminOnlyChecker", "Permission"]


class Permission(StrEnum):
    MANAGE_CONNECTIONS = "manage_connections"
    MANAGE_QUERIES = "manage_selections_and_queries"
    RUN_PIPELINES = "run_pipelines"
    READ_RESULTS = "read_results"
    VIEW_AUDIT = VIEW_AUDIT
