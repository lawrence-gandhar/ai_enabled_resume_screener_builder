"""What the module needs from a model server. Nothing here is specific to one server."""

from typing import Protocol, TypeVar

from pydantic import BaseModel

EMBEDDING_SIZE = 768
Reply = TypeVar("Reply", bound=BaseModel)


class ModelError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Embedder(Protocol):
    model: str

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    async def embed_queries(self, texts: list[str]) -> list[list[float]]: ...


class LanguageModel(Protocol):
    async def generate(self, system: str, user: str, schema: type[Reply]) -> Reply:
        """Answer in the shape of `schema`."""


class ModelStatus(Protocol):
    async def check(self) -> None:
        """Raise ModelError unless the server answers and has the models."""
