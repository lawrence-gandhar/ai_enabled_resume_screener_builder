from app.modules.data_management.connections.adapters.base import AdapterError, ConnectionParams, ServerInfo


class FakeAdapter:
    """Stands in for a real database server; records what it was asked to open."""

    def __init__(self) -> None:
        self.calls: list[ConnectionParams] = []
        self.failure: str | None = None

    async def test(self, params: ConnectionParams) -> ServerInfo:
        self.calls.append(params)
        if self.failure:
            raise AdapterError(self.failure)
        return ServerInfo("PostgreSQL 16.4", 12)


async def resolve(host: str, port: int) -> list[str]:
    table = {"postgres": ["10.0.0.5"], "alias-of-own": ["10.0.0.5"], "nowhere": []}
    return table.get(host, ["10.9.9.9"])


def form(**changes) -> dict[str, str]:
    return {"name": "HR system", "engine": "postgresql", "host": "db.example.com", "port": "5432",
            "database": "hr", "username": "reader", "password": "s3cret-value", "tls_mode": "verify-full",
            "ca_certificate": ""} | changes
