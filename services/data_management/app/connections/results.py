"""Outcome of a connection test, in words an admin can act on."""

from dataclasses import dataclass

# Order in which a connection is established; used to show where it stopped.
STAGES = ("network", "encryption", "login", "database")

FAILURES = {
    "host_not_found": ("network", "That host name could not be found. Check the spelling."),
    "host_not_allowed": ("network", "Connections to this host are not allowed."),
    "connection_failed": ("network", "Nothing answered. Check the host, port and firewall."),
    "timeout": ("network", "The server took too long to answer. Check the host, port and firewall."),
    "tls_failed": ("encryption", "Encryption could not be set up. Check the encryption setting and certificate."),
    "authentication_failed": ("login", "The server rejected the login. Check the username, password and access rules."),
    "database_not_found": ("database", "The login worked, but that database does not exist."),
    "password_unreadable": ("login", "The stored password cannot be read. Enter it again."),
}


@dataclass(frozen=True)
class TestOutcome:
    ok: bool
    code: str = ""
    stage: str = ""
    message: str = ""
    server_version: str = ""
    latency_ms: int = 0


def success(version: str, latency_ms: int) -> TestOutcome:
    return TestOutcome(True, message=f"Connected to {version} in {latency_ms} ms.",
                       server_version=version, latency_ms=latency_ms)


def failure(code: str) -> TestOutcome:
    stage, message = FAILURES.get(code, FAILURES["connection_failed"])
    return TestOutcome(False, code, stage, message)
