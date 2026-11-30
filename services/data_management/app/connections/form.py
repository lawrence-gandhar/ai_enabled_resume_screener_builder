"""Validation of what an admin types."""

import re
import ssl
from dataclasses import dataclass, field

ENGINES = {"postgresql": ("PostgreSQL", 5432)}
TLS_MODES = {
    "verify-full": "Verify certificate and host name (recommended)",
    "verify-ca": "Verify certificate only",
    "require": "Encrypt without verifying",
    "disable": "No encryption",
}
# No commas, slashes or spaces: those mean "several hosts" or "local socket" to the driver.
_HOST = re.compile(r"[A-Za-z0-9._:-]{1,253}")


class InvalidConnection(Exception):
    def __init__(self, errors: dict[str, str]) -> None:
        super().__init__(", ".join(errors))
        self.errors = errors


@dataclass(frozen=True)
class ConnectionForm:
    name: str
    engine: str
    host: str
    port: int
    database: str
    username: str
    password: str = field(repr=False)
    tls_mode: str = "verify-full"
    ca_certificate: str = ""


def _is_certificate(text: str) -> bool:
    try:
        ssl.create_default_context().load_verify_locations(cadata=text)
    except (ssl.SSLError, ValueError):
        return False
    return True


def parse(data: dict[str, str]) -> ConnectionForm:
    value = {name: str(data.get(name, "")).strip() for name in
             ("name", "engine", "host", "port", "database", "username", "tls_mode", "ca_certificate")}
    password = str(data.get("password", ""))
    errors: dict[str, str] = {}

    for name, label, limit in (("name", "a name", 100), ("database", "the database name", 128),
                               ("username", "a username", 128)):
        if not value[name]:
            errors[name] = f"Enter {label}."
        elif len(value[name]) > limit:
            errors[name] = f"Use {limit} characters or fewer."
        elif not value[name].isprintable():
            errors[name] = "Remove control characters."
    if "=" in value["database"] or "://" in value["database"]:
        errors["database"] = "Enter only the database name, not a connection string."
    if value["engine"] not in ENGINES:
        errors["engine"] = "Choose a supported engine."
    if not _HOST.fullmatch(value["host"]):
        errors["host"] = "Enter one host name or IP address, without spaces or slashes."
    port = int(value["port"]) if re.fullmatch(r"[0-9]{1,5}", value["port"]) else 0
    if not 1 <= port <= 65535:
        errors["port"] = "Enter a port from 1 to 65535."
    if "\x00" in password or len(password) > 1024:
        errors["password"] = "This password contains unsupported characters or is too long."
    if value["tls_mode"] not in TLS_MODES:
        errors["tls_mode"] = "Choose an encryption setting."
    certificate = value["ca_certificate"]
    if certificate and (len(certificate) > 65_536 or not _is_certificate(certificate)):
        errors["ca_certificate"] = "Paste a certificate in PEM format, including the BEGIN and END lines."

    if errors:
        raise InvalidConnection(errors)
    return ConnectionForm(**value | {"port": port, "password": password})
