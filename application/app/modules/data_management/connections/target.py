"""Decides which network destinations a connection may use."""

import asyncio
import socket
from collections.abc import Awaitable, Callable, Sequence

from app.modules.data_management.connections.adapters.base import AdapterError

Resolver = Callable[[str, int], Awaitable[list[str]]]


async def system_resolver(host: str, port: int) -> list[str]:
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return []
    return list(dict.fromkeys(item[4][0] for item in found))


class TargetGuard:
    def __init__(self, own_host: str | None, own_port: int, allowed_hosts: Sequence[str] = (),
                 resolve: Resolver = system_resolver) -> None:
        self._own_host, self._own_port = own_host, own_port
        self._allowed = {host.lower() for host in allowed_hosts}
        self._resolve = resolve

    async def address_for(self, host: str, port: int) -> str:
        """Return the checked address to dial, so the name cannot change afterwards."""
        if self._allowed and host.lower() not in self._allowed:
            raise AdapterError("host_not_allowed")
        addresses = await self._resolve(host, port)
        if not addresses:
            raise AdapterError("host_not_found")
        if self._own_host and port == self._own_port:
            if set(addresses) & set(await self._resolve(self._own_host, port)):
                raise AdapterError("host_not_allowed")
        return addresses[0]
