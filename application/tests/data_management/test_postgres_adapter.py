"""Error mapping runs always; live tests need TEST_PG_HOST (a throwaway server)."""

import asyncio
import os

import pytest

from app.modules.data_management.connections.adapters.base import AdapterError, ConnectionParams
from app.modules.data_management.connections.adapters.postgresql import PostgresAdapter, classify


@pytest.mark.parametrize(("message", "code"), [
    ('connection failed: FATAL:  password authentication failed for user "x"', "authentication_failed"),
    ('FATAL:  no pg_hba.conf entry for host "1.2.3.4"', "authentication_failed"),
    ('FATAL:  database "nope" does not exist', "database_not_found"),
    ("server does not support SSL, but SSL was required", "tls_failed"),
    ("SSL error: certificate verify failed", "tls_failed"),
    ("connection timeout expired", "timeout"),
    ("connection refused", "connection_failed"),
])
def test_driver_messages_map_to_stable_codes(message, code):
    assert classify(message) == code


live = pytest.mark.skipif(not os.getenv("TEST_PG_HOST"), reason="no test PostgreSQL server")


def params(**changes) -> ConnectionParams:
    values = dict(host=os.getenv("TEST_PG_HOST"), address=os.getenv("TEST_PG_HOST"),
                  port=int(os.getenv("TEST_PG_PORT", "5432")), database="postgres", username="postgres",
                  password=os.getenv("TEST_PG_PASSWORD", ""), tls_mode="disable", ca_certificate="")
    return ConnectionParams(**values | changes)


@live
def test_live_connection_reports_version():
    info = asyncio.run(PostgresAdapter(5).test(params()))
    assert info.version.startswith("PostgreSQL ") and info.latency_ms >= 0


@live
@pytest.mark.parametrize(("changes", "code"), [
    ({"password": "wrong"}, "authentication_failed"), ({"database": "missing_db"}, "database_not_found"),
    ({"tls_mode": "require"}, "tls_failed"), ({"port": 1}, "connection_failed")])
def test_live_failures(changes, code):
    with pytest.raises(AdapterError) as error:
        asyncio.run(PostgresAdapter(5).test(params(**changes)))
    assert error.value.code == code
