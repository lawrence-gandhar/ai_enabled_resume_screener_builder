import asyncio
import json
import os

import httpx
import pytest
from pydantic import BaseModel

from app.modules.resume_builder.llm.base import ModelError
from app.modules.resume_builder.llm.ollama import OllamaClient


class Answer(BaseModel):
    word: str


def client(handler, url="http://models:11434", embed="nomic-embed-text") -> OllamaClient:
    return OllamaClient(url, "qwen3:4b", embed, timeout=5, context_size=8192, transport=httpx.MockTransport(handler))


def test_generation_requests_a_fixed_json_shape():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content), path=request.url.path)
        return httpx.Response(200, json={"message": {"content": '{"word": "hi"}'}})

    assert asyncio.run(client(handler).generate("sys", "user", Answer)).word == "hi"
    assert seen["path"] == "/api/chat" and seen["format"] == Answer.model_json_schema()
    assert seen["think"] is False and seen["stream"] is False
    assert seen["options"] == {"num_ctx": 8192, "temperature": 0}


def test_embedding_uses_task_prefixes():
    sent = []

    def handler(request):
        sent.extend(json.loads(request.content)["input"])
        return httpx.Response(200, json={"embeddings": [[0.0] * 768]})

    asyncio.run(client(handler).embed_documents(["a"]))
    asyncio.run(client(handler).embed_queries(["b"]))
    assert sent == ["search_document: a", "search_query: b"]


def raising(error):
    def handler(request):
        raise error
    return handler


@pytest.mark.parametrize(("handler", "code"), [
    (raising(httpx.ConnectError("no")), "model_unreachable"),
    (raising(httpx.ReadTimeout("slow")), "model_timeout"),
    (lambda r: httpx.Response(404, json={"error": "model not found"}), "model_missing"),
    (lambda r: httpx.Response(500, text="boom"), "model_error"),
    (lambda r: httpx.Response(200, text="<html>"), "model_bad_reply"),
    (lambda r: httpx.Response(200, json={"message": {"content": "not json"}}), "model_bad_reply"),
])
def test_failures_have_stable_codes(handler, code):
    with pytest.raises(ModelError) as error:
        asyncio.run(client(handler).generate("s", "u", Answer))
    assert error.value.code == code


def test_wrong_vector_size_is_refused():
    handler = lambda r: httpx.Response(200, json={"embeddings": [[0.0] * 1024]})
    with pytest.raises(ModelError) as error:
        asyncio.run(client(handler).embed_documents(["a"]))
    assert error.value.code == "embedding_size"


def test_no_address_is_reported_as_not_configured():
    with pytest.raises(ModelError) as error:
        asyncio.run(client(lambda r: httpx.Response(200), url="").check())
    assert error.value.code == "model_not_configured"


@pytest.mark.parametrize(("names", "ok"), [
    (["qwen3:4b", "nomic-embed-text:latest"], True), (["qwen3:4b"], False), (["nomic-embed-text:latest"], False)])
def test_check_needs_both_models(names, ok):
    handler = lambda r: httpx.Response(200, json={"models": [{"name": n} for n in names]})
    if ok:
        asyncio.run(client(handler).check())
    else:
        with pytest.raises(ModelError) as error:
            asyncio.run(client(handler).check())
        assert error.value.code == "model_missing"


@pytest.mark.skipif(not os.getenv("TEST_OLLAMA_URL"), reason="no Ollama address given")
def test_live_ollama():
    live = OllamaClient(os.environ["TEST_OLLAMA_URL"], os.getenv("TEST_OLLAMA_CHAT", "qwen3:4b"),
                        "nomic-embed-text", timeout=600, context_size=4096)
    asyncio.run(live.check())
    assert len(asyncio.run(live.embed_documents(["hello"]))[0]) == 768
    assert asyncio.run(live.generate("Reply in JSON.", "Say the word hi.", Answer)).word


class Optional_(BaseModel):
    word: str = ""
    items: list[Answer] = []


def test_every_field_is_required_of_the_model():
    """Fields with defaults may be skipped by the model, which left real CVs almost empty."""
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": "{}"}})

    asyncio.run(client(handler).generate("s", "u", Optional_))
    schema = seen["format"]
    assert schema["required"] == ["word", "items"] and schema["$defs"]["Answer"]["required"] == ["word"]
    assert "default" not in json.dumps(schema)
