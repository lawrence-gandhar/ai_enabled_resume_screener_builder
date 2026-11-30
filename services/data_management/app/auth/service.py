import hmac
from typing import Protocol

from app.security.permissions import Actor


class Authenticator(Protocol):
    def verify(self, username: str, password: str) -> Actor | None: ...


class EnvAdminAuthenticator:
    """The single admin whose login comes from the environment."""

    def __init__(self, username: str, password: str) -> None:
        self._username, self._password = username, password

    def verify(self, username: str, password: str) -> Actor | None:
        # Compare both, as bytes: constant time, and safe for non-ASCII input.
        name_ok = hmac.compare_digest(username.encode(), self._username.encode())
        password_ok = hmac.compare_digest(password.encode(), self._password.encode())
        return Actor(self._username, is_admin=True) if name_ok and password_ok else None

    def known_name(self, username: str) -> str:
        """Name safe to record: people sometimes type a password as the username."""
        return username if username == self._username else "unknown"

    def actor_for(self, username: str | None) -> Actor | None:
        return Actor(self._username, is_admin=True) if username == self._username else None
