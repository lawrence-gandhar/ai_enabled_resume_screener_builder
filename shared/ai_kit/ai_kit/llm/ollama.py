import logging

import httpx
from pydantic import ValidationError

from ai_kit.llm.base import EMBEDDING_SIZE, ModelError, Reply
from ai_kit.settings import AISettings

logger = logging.getLogger(__name__)
BATCH = 16


def _require_everything(node):
    """The same JSON schema with every property required, so the model cannot skip one."""
    if isinstance(node, list):
        return [_require_everything(item) for item in node]
    if not isinstance(node, dict):
        return node
    strict = {key: _require_everything(value) for key, value in node.items() if key != "default"}
    if "properties" in strict:
        strict["required"] = list(strict["properties"])
    return strict


class OllamaClient:
    """Embeddings, structured generation and status from one Ollama server."""

    def __init__(self, url: str, chat_model: str, embed_model: str, timeout: int, context_size: int,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._url, self._chat, self.model = url.rstrip("/"), chat_model, embed_model
        self._timeout, self._context, self._transport = timeout, context_size, transport

    async def _call(self, method: str, path: str, body: dict | None = None, timeout: int | None = None) -> dict:
        if not self._url:
            raise ModelError("model_not_configured")
        try:
            async with httpx.AsyncClient(base_url=self._url, transport=self._transport,
                                         timeout=httpx.Timeout(timeout or self._timeout, connect=10)) as client:
                response = await client.request(method, path, json=body)
        except httpx.TimeoutException:
            raise ModelError("model_timeout") from None
        except (httpx.HTTPError, httpx.InvalidURL):
            raise ModelError("model_unreachable") from None
        if response.status_code >= 400:
            # The status only: replies can repeat the prompt, which holds resume text.
            logger.warning("Model server error", extra={"context": {"path": path, "status": response.status_code}})
            raise ModelError("model_missing" if response.status_code == 404 else "model_error")
        try:
            return response.json()
        except ValueError:
            raise ModelError("model_bad_reply") from None

    async def generate(self, system: str, user: str, schema: type[Reply]) -> Reply:
        data = await self._call("POST", "/api/chat", {
            "model": self._chat, "stream": False, "think": False, "format": _require_everything(schema.model_json_schema()),
            "options": {"num_ctx": self._context, "temperature": 0},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        })
        try:
            return schema.model_validate_json(data["message"]["content"])
        except (KeyError, TypeError, ValidationError):
            raise ModelError("model_bad_reply") from None

    async def _embed(self, texts: list[str], task: str) -> list[list[float]]:
        # nomic models expect the purpose of each text as a prefix.
        prefix = f"{task}: " if "nomic" in self.model else ""
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH):
            batch = [prefix + text for text in texts[start:start + BATCH]]
            data = await self._call("POST", "/api/embed", {"model": self.model, "input": batch})
            found = data.get("embeddings")
            if not isinstance(found, list) or len(found) != len(batch):
                raise ModelError("model_bad_reply")
            if any(len(vector) != EMBEDDING_SIZE for vector in found):
                raise ModelError("embedding_size")
            vectors.extend(found)
        return vectors

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return await self._embed(texts, "search_document")

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return await self._embed(texts, "search_query")

    async def check(self) -> None:
        data = await self._call("GET", "/api/tags", timeout=5)
        names = {item.get("name") for item in data.get("models", [])}
        for wanted in (self._chat, self.model):
            if wanted not in names and f"{wanted}:latest" not in names:
                raise ModelError("model_missing")


def ollama_client(settings: AISettings) -> OllamaClient:
    return OllamaClient(settings.ollama_url, settings.ollama_chat_model, settings.ollama_embed_model,
                        settings.ollama_timeout, settings.ollama_context_size)
