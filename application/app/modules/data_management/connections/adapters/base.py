"""What every database engine adapter provides. Nothing here is engine specific."""

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class ConnectionParams:
    host: str
    address: str  # the checked IP address actually dialled
    port: int
    database: str
    username: str
    password: str = field(repr=False)
    tls_mode: str = "verify-full"
    ca_certificate: str = ""


@dataclass(frozen=True)
class ServerInfo:
    version: str
    latency_ms: int


class AdapterError(Exception):
    """A defined failure code; technical detail goes to the log, not to callers."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class DatabaseAdapter(Protocol):
    async def test(self, params: ConnectionParams) -> ServerInfo: ...
