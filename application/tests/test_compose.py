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
    assert services["portal"].get("volumes") == ["./certs:/certs:ro"] and "extra_hosts" not in services["portal"]  # only the HTTPS certificate


def test_the_portal_runs_its_own_application_on_this_computer(services):
    portal = services["portal"]
    assert "app.portal:build" in portal["command"]
    assert portal["ports"] == ["${PORTAL_BIND:-127.0.0.1}:${PORTAL_PORT:-8001}:8000"]
    assert portal["environment"]["COOKIE_SECURE"] == "${PORTAL_COOKIE_SECURE:-${COOKIE_SECURE:-true}}"


@pytest.mark.parametrize("name", ["web", "worker"])
def test_links_point_at_the_portal(services, name):
    assert services[name]["environment"]["PORTAL_URL"] == "${PORTAL_URL:-https://localhost:${PORTAL_PORT:-8001}}"


@pytest.fixture(scope="module")
def project():
    return yaml.safe_load((ROOT / "compose.yaml").read_text())


def networks(service) -> set[str]:
    return set(service.get("networks", ["default"]))


def test_the_portal_shares_a_network_only_with_the_database_and_redis(services):
    portal = networks(services["portal"])
    reachable = {name for name, service in services.items() if name != "portal" and networks(service) & portal}
    assert reachable == {"postgres", "redis"}
    # The others still reach the database and Redis on the network they always used.
    for name in ("postgres", "redis"):
        assert "default" in networks(services[name])


def test_the_portal_network_has_a_known_gateway_for_a_proxy(project):
    [address] = project["networks"]["portal"]["ipam"]["config"]
    assert address == {"subnet": "${PORTAL_SUBNET_PREFIX:-172.31.250}.0/24",
                       "gateway": "${PORTAL_SUBNET_PREFIX:-172.31.250}.1"}


def test_no_visitor_may_name_their_own_address_unless_a_proxy_is_set(services):
    assert services["portal"]["environment"]["FORWARDED_ALLOW_IPS"] == "${PORTAL_PROXY_IPS:-127.0.0.1}"


def test_the_checkpoint_tables_are_made_once_by_the_migrate_service(services):
    command = " ".join(services["migrate"]["command"])
    assert "alembic upgrade head" in command and "app.checkpoints" in command
