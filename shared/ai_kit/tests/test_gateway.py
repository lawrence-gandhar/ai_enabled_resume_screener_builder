import asyncio
import json
import os

import httpx
import pytest
from pydantic import BaseModel

from ai_kit.llm.base import ModelError
from ai_kit.llm.gateway import GatewayClient


class Answer(BaseModel):
    word: str


def client(handler, url="http://gateway:8000", embed="nomic-embed-text", chat_key="chat-key",
           embed_key="embed-key") -> GatewayClient:
    return GatewayClient(url, chat_key, embed_key, "chat-model", embed, timeout=5,
                         transport=httpx.MockTransport(handler))


def embeddings(count=1, size=768):
    return {"data": [{"index": i, "embedding": [0.0] * size} for i in range(count)]}


def test_generation_requests_a_fixed_json_shape():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content), path=request.url.path, auth=request.headers["authorization"])
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"word": "hi"}'}}]})

    assert asyncio.run(client(handler).generate("sys", "user", Answer)).word == "hi"
    assert seen["path"] == "/v1/chat/completions" and seen["auth"] == "Bearer chat-key"
    assert seen["model"] == "chat-model" and seen["temperature"] == 0
    assert seen["response_format"] == {"type": "json_schema", "json_schema": {
        "name": "Answer", "strict": True, "schema": Answer.model_json_schema()}}
    assert seen["messages"] == [{"role": "system", "content": "sys"}, {"role": "user", "content": "user"}]


def test_embedding_uses_task_prefixes():
    sent = []

    def handler(request):
        sent.extend(json.loads(request.content)["input"])
        assert request.url.path == "/v1/embeddings" and request.headers["authorization"] == "Bearer embed-key"
        return httpx.Response(200, json=embeddings())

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
    (lambda r: httpx.Response(401, json={"error": "bad key"}), "model_unauthorized"),
    (lambda r: httpx.Response(403, json={"error": "not granted"}), "model_unauthorized"),
    (lambda r: httpx.Response(429, json={"error": "quota"}), "model_rate_limited"),
    (lambda r: httpx.Response(500, text="boom"), "model_error"),
    (lambda r: httpx.Response(200, text="<html>"), "model_bad_reply"),
    (lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]}), "model_bad_reply"),
    (lambda r: httpx.Response(200, json={"choices": []}), "model_bad_reply"),
])
def test_failures_have_stable_codes(handler, code):
    with pytest.raises(ModelError) as error:
        asyncio.run(client(handler).generate("s", "u", Answer))
    assert error.value.code == code


def test_wrong_vector_size_is_refused():
    handler = lambda r: httpx.Response(200, json=embeddings(size=1024))
    with pytest.raises(ModelError) as error:
        asyncio.run(client(handler).embed_documents(["a"]))
    assert error.value.code == "embedding_size"


def test_embeddings_are_put_back_in_order():
    body = {"data": [{"index": 1, "embedding": [1.0] * 768}, {"index": 0, "embedding": [0.0] * 768}]}
    vectors = asyncio.run(client(lambda r: httpx.Response(200, json=body)).embed_documents(["a", "b"]))
    assert vectors[0][0] == 0.0 and vectors[1][0] == 1.0


def test_a_missing_key_is_reported_as_not_configured():
    with pytest.raises(ModelError) as error:
        asyncio.run(client(lambda r: httpx.Response(200), chat_key="").generate("s", "u", Answer))
    assert error.value.code == "model_not_configured"


def test_no_address_is_reported_as_not_configured():
    with pytest.raises(ModelError) as error:
        asyncio.run(client(lambda r: httpx.Response(200), url="").check())
    assert error.value.code == "model_not_configured"


def status_handler(chat, embed_status=200):
    """The chat key lists chat models; embeddings are tried with the embed key."""
    def handler(request):
        if request.url.path == "/v1/models":
            assert request.headers["authorization"] == "Bearer chat-key"
            return httpx.Response(200, json={"data": [{"id": n} for n in chat]})
        assert request.url.path == "/v1/embeddings" and request.headers["authorization"] == "Bearer embed-key"
        return httpx.Response(embed_status, json=embeddings() if embed_status == 200 else {"error": "no"})
    return handler


@pytest.mark.parametrize(("chat", "embed_status", "code"), [
    (["chat-model"], 200, None), ([], 200, "model_missing"), (["other"], 200, "model_missing"),
    (["chat-model"], 404, "model_missing"), (["chat-model"], 401, "model_unauthorized")])
def test_check_needs_both_models_to_answer(chat, embed_status, code):
    if code is None:
        asyncio.run(client(status_handler(chat, embed_status)).check())
    else:
        with pytest.raises(ModelError) as error:
            asyncio.run(client(status_handler(chat, embed_status)).check())
        assert error.value.code == code


@pytest.mark.skipif(not os.getenv("TEST_LLM_URL"), reason="no gateway address given")
def test_live_gateway():
    live = GatewayClient(os.environ["TEST_LLM_URL"], os.environ["TEST_LLM_CHAT_KEY"], os.environ["TEST_LLM_EMBED_KEY"],
                         os.environ["TEST_LLM_CHAT_MODEL"], os.environ["TEST_LLM_EMBED_MODEL"], timeout=600)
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
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    asyncio.run(client(handler).generate("s", "u", Optional_))
    schema = seen["response_format"]["json_schema"]["schema"]
    assert schema["required"] == ["word", "items"] and schema["$defs"]["Answer"]["required"] == ["word"]
    assert "default" not in json.dumps(schema)
