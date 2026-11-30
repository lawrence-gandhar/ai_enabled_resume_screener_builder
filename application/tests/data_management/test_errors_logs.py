import json
import logging

from litestar import Litestar, get
from litestar.testing import TestClient

from service_kit.errors import AppError, ErrorCode, exception_handlers
from service_kit.logs import JsonFormatter, RequestIdMiddleware, request_id_var


def _format(**extra) -> dict:
    record = logging.makeLogRecord({"msg": "hello", "levelname": "INFO", **extra})
    return json.loads(JsonFormatter().format(record))


def test_log_line_is_json_with_request_id():
    token = request_id_var.set("req-1")
    try:
        line = _format()
    finally:
        request_id_var.reset(token)
    assert line["message"] == "hello"
    assert line["request_id"] == "req-1"


def test_sensitive_keys_are_masked_at_any_depth():
    line = _format(context={"password": "p1", "nested": [{"api_token": "t1", "secret_key": "s1"}], "host": "db"})
    assert line["context"] == {"password": "***", "nested": [{"api_token": "***", "secret_key": "***"}], "host": "db"}


@get("/boom")
async def boom() -> None:
    raise RuntimeError("password=hunter2")


@get("/known")
async def known() -> None:
    raise AppError(ErrorCode.PERMISSION_DENIED, "Not allowed", 403)


def _client() -> TestClient:
    return TestClient(
        Litestar([boom, known], middleware=[RequestIdMiddleware()], exception_handlers=exception_handlers, logging_config=None)
    )


def test_unexpected_error_hides_details():
    with _client() as client:
        response = client.get("/boom")
    assert response.status_code == 500
    body = response.json()
    assert body["code"] == "internal_error"
    assert body["request_id"] == response.headers["x-request-id"]
    assert "hunter2" not in response.text and "Traceback" not in response.text


def test_known_error_returns_stable_code():
    with _client() as client:
        response = client.get("/known")
    assert response.status_code == 403
    assert response.json()["code"] == "permission_denied"


def test_server_loggers_use_the_json_handler():
    from service_kit.logs import configure_logging

    logger = logging.getLogger("uvicorn.error")
    logger.handlers, logger.propagate = [logging.StreamHandler()], False
    root = logging.getLogger()
    saved = root.handlers[:], root.level
    try:
        configure_logging()
        assert logger.handlers == [] and logger.propagate
        assert isinstance(root.handlers[0].formatter, JsonFormatter)
    finally:
        root.handlers[:], root.level = saved
