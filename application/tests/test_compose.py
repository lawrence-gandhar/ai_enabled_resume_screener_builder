"""The portal is given only what it needs, and listens only on this computer unless asked."""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def services():
    return yaml.safe_load((ROOT / "compose.yaml").read_text())["services"]


def test_the_portal_gets_no_admin_login_or_encryption_key(services):
    assert set(services["portal"]["environment"]) == {
        "DATABASE_URL", "REDIS_URL", "ENVIRONMENT", "SECRET_KEY", "COOKIE_SECURE", "FORWARDED_ALLOW_IPS"}
    assert "env_file" not in services["portal"]


def test_the_portal_reaches_no_files_and_no_host_services(services):
    assert "volumes" not in services["portal"] and "extra_hosts" not in services["portal"]


def test_the_portal_runs_its_own_application_on_this_computer(services):
    portal = services["portal"]
    assert "app.portal:build" in portal["command"]
    assert portal["ports"] == ["${PORTAL_BIND:-127.0.0.1}:${PORTAL_PORT:-8001}:8000"]
    assert portal["environment"]["COOKIE_SECURE"] == "${PORTAL_COOKIE_SECURE:-${COOKIE_SECURE:-true}}"


@pytest.mark.parametrize("name", ["web", "worker"])
def test_links_point_at_the_portal(services, name):
    assert services[name]["environment"]["PORTAL_URL"] == "${PORTAL_URL:-http://localhost:${PORTAL_PORT:-8001}}"
