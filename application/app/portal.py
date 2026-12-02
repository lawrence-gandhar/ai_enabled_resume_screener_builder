"""The test portal: a second web application for the people who take tests.

It accepts participant accounts only, has none of the Admin's pages and is given neither the Admin's
password nor the encryption key.
"""

import hashlib
from pathlib import Path

from litestar import Litestar
from service_kit.app import LoginPage, Product, build_resources, create_web_app
from service_kit.auth.limiter import MAX_ATTEMPTS, LoginLimiter
from service_kit.config import CoreSettings, load
from service_kit.logs import configure_logging
from ui_kit import Brand, Step

from app import modules

APP_DIR = Path(__file__).parent
ATTEMPTS_PER_ADDRESS = 50  # many people may share one address


def login_limits(client: str, username: str) -> list[tuple[str, int]]:
    # Hashed: people sometimes type a password as the username, and of any length.
    name = hashlib.sha256(username.strip().casefold().encode()).hexdigest()
    return [(f"portal:{client}:{name}", MAX_ATTEMPTS), (f"portal:{client}", ATTEMPTS_PER_ADDRESS)]


PRODUCT = Product(
    brand=Brand("Resume Screener", "Test portal", "la-clipboard-check"),
    cookie_prefix="portal",
    navigation=(),
    audit_actions={},
    login=LoginPage("Log in with the username and password you were given to see your tests.",
                    "Your account", "Your tests", "Ask the person who invited you if you cannot log in.",
                    (Step("login", "Log in"), Step("test", "Test"), Step("result", "Result"))),
    sign_in_target="test portal",
    return_to=r"/tests/[0-9a-f]{32}",
    login_limits=login_limits,
)


def create_portal(
    settings: CoreSettings,
    *,
    stores: dict | None = None,
    limiter: LoginLimiter | None = None,
    health_checks: dict | None = None,
) -> Litestar:
    resources = build_resources(settings)
    part = modules.interview_management.portal(
        resources.sessions, resources.audit, modules.resume_builder.directory(resources.sessions))
    return create_web_app(
        settings, resources, PRODUCT, authenticator=part.authenticator, permissions=part.permissions,
        shared_handlers=(), session_namespace="portal_sessions", template_dirs=[part.templates],
        vendor_dir=APP_DIR / "vendor", handlers=part.handlers, state=part.state, stores=stores, limiter=limiter,
        health_checks=health_checks,
    )


def build() -> Litestar:
    """Entry point for the portal's web server."""
    configure_logging()
    return create_portal(load(CoreSettings))
