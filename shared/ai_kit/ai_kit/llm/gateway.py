import logging

import httpx
from pydantic import ValidationError

from ai_kit.llm.base import EMBEDDING_SIZE, ModelError, Reply
from ai_kit.llm.replies import correction, parse
from ai_kit.settings import AISettings

logger = logging.getLogger(__name__)
BATCH = 16
_FAILURES = {401: "model_unauthorized", 403: "model_unauthorized", 404: "model_missing",
             429: "model_rate_limited", 502: "model_unavailable", 503: "model_unavailable",
             504: "model_unavailable"}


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


class GatewayClient:
    """Embeddings, structured generation and status from one OpenAI-compatible gateway.

    A gateway key covers one service, so chat and embeddings each have their own key."""

    def __init__(self, url: str, chat_key: str, embed_key: str, chat_model: str, embed_model: str, timeout: int,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._url, self._chat_key, self._embed_key = url.rstrip("/"), chat_key, embed_key
        self._chat, self.model = chat_model, embed_model
        self._timeout, self._transport = timeout, transport

    async def _call(self, method: str, path: str, key: str, body: dict | None = None, timeout: int | None = None) -> dict:
        if not self._url or not key:
            raise ModelError("model_not_configured")
        try:
            async with httpx.AsyncClient(base_url=self._url, transport=self._transport,
                                         headers={"Authorization": f"Bearer {key}"},
                                         timeout=httpx.Timeout(timeout or self._timeout, connect=10)) as client:
                response = await client.request(method, path, json=body)
        except httpx.TimeoutException:
            raise ModelError("model_timeout") from None
        except (httpx.HTTPError, httpx.InvalidURL):
            raise ModelError("model_unreachable") from None
        if response.status_code >= 400:
            # The status only: replies can repeat the prompt, which holds resume text.
            logger.warning("Model server error", extra={"context": {"path": path, "status": response.status_code}})
            raise ModelError(_FAILURES.get(response.status_code, "model_error"))
        try:
            return response.json()
        except ValueError:
            raise ModelError("model_bad_reply") from None

    async def generate(self, system: str, user: str, schema: type[Reply]) -> Reply:
        """Ask for `schema`. A reply that cannot be used is asked for once more, told what was wrong and given
        the exact shape, because some gateways do not enforce `response_format`. Its own words are not sent back."""
        strict = _require_everything(schema.model_json_schema())
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        for attempt in (1, 2):
            data = await self._call("POST", "/v1/chat/completions", self._chat_key, {
                "model": self._chat, "temperature": 0,
                "response_format": {"type": "json_schema", "json_schema": {
                    "name": schema.__name__, "strict": True, "schema": strict}},
                "messages": messages,
            })
            try:
                content = data["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError):
                content = ""
            try:
                return parse(schema, content)
            except ValidationError as error:
                if attempt == 2:
                    raise ModelError("model_bad_reply") from None
                messages = [*messages, {"role": "user", "content": correction(error, strict)}]
        raise ModelError("model_bad_reply")  # unreachable: the loop returns or raises

    async def _embed(self, texts: list[str], task: str) -> list[list[float]]:
        # nomic models expect the purpose of each text as a prefix.
        prefix = f"{task}: " if "nomic" in self.model else ""
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH):
            batch = [prefix + text for text in texts[start:start + BATCH]]
            data = await self._call("POST", "/v1/embeddings", self._embed_key, {"model": self.model, "input": batch})
            try:
                found = [item["embedding"] for item in sorted(data["data"], key=lambda item: item["index"])]
            except (KeyError, TypeError):
                raise ModelError("model_bad_reply") from None
            if len(found) != len(batch) or not all(isinstance(vector, list) for vector in found):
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
        """Both models must answer: started in the portal and granted to the key's user.

        The gateway lists only chat models under /v1/models, so the embedding model is tried with
        one short text instead."""
        data = await self._call("GET", "/v1/models", self._chat_key, timeout=5)
        try:
            names = {item.get("id") for item in data["data"]}
        except (KeyError, TypeError, AttributeError):
            raise ModelError("model_bad_reply") from None
        if self._chat not in names:
            raise ModelError("model_missing")
        await self._embed(["check"], "search_query")


def gateway_client(settings: AISettings) -> GatewayClient:
    return GatewayClient(settings.llm_url, settings.llm_chat_key.get_secret_value(),
                         settings.llm_embed_key.get_secret_value(), settings.llm_chat_model,
                         settings.llm_embed_model, settings.llm_timeout)
