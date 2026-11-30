import logging
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import psycopg

from app.modules.data_management.connections.adapters.base import AdapterError, ConnectionParams, ServerInfo

logger = logging.getLogger(__name__)
SYSTEM_CA_FILE = Path("/etc/ssl/certs/ca-certificates.crt")


def classify(message: str) -> str:
    """libpq gives no error code for failed connections, only text."""
    text = message.lower()
    if "password authentication failed" in text or "pg_hba.conf" in text or "no password supplied" in text:
        return "authentication_failed"
    if "database" in text and "does not exist" in text:
        return "database_not_found"
    if "ssl" in text or "certificate" in text:
        return "tls_failed"
    if "timeout" in text:
        return "timeout"
    return "connection_failed"


@contextmanager
def _root_certificate(params: ConnectionParams):
    if not params.tls_mode.startswith("verify"):
        yield {}
    elif params.ca_certificate:
        with tempfile.NamedTemporaryFile("w", suffix=".pem") as handle:
            handle.write(params.ca_certificate)
            handle.flush()
            yield {"sslrootcert": handle.name}
    else:
        yield {"sslrootcert": str(SYSTEM_CA_FILE) if SYSTEM_CA_FILE.exists() else "system"}


class PostgresAdapter:
    def __init__(self, connect_timeout: int = 10) -> None:
        self._timeout = connect_timeout

    async def test(self, params: ConnectionParams) -> ServerInfo:
        started = time.monotonic()
        try:
            with _root_certificate(params) as certificate:
                # A new unpooled connection each time, closed as soon as it has answered.
                async with await psycopg.AsyncConnection.connect(
                    host=params.host, hostaddr=params.address, port=params.port, dbname=params.database,
                    user=params.username, password=params.password, sslmode=params.tls_mode,
                    connect_timeout=self._timeout, options="-c default_transaction_read_only=on",
                    **certificate,
                ) as connection:
                    cursor = await connection.execute("SHOW server_version")
                    (version,) = await cursor.fetchone()
        except psycopg.Error as error:
            detail = str(error).replace(params.password, "***") if params.password else str(error)
            code = classify(detail)
            logger.warning("Database connection failed", extra={"context": {
                "host": params.host, "port": params.port, "code": code, "detail": detail[:500]}})
            raise AdapterError(code) from None
        latency = round((time.monotonic() - started) * 1000)
        return ServerInfo(f"PostgreSQL {version.split()[0]}", latency)
