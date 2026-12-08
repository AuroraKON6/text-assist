import re

from fastapi.testclient import TestClient

from app.llm.base import LLMProvider
from app.llm.factory import set_provider
from app.main import app

_SAFE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
AUDIT_BODY = {"content": "这是一段普通稿件。", "contentType": "article", "attachments": []}


def test_missing_request_id_is_generated():
    client = TestClient(app)
    response = client.get("/api/health")
    request_id = response.headers.get("X-Request-ID")
    assert request_id
    assert _SAFE_PATTERN.match(request_id)


def test_valid_client_request_id_is_reused():
    client = TestClient(app)
    response = client.get("/api/health", headers={"X-Request-ID": "req-123_ABC"})
    assert response.headers.get("X-Request-ID") == "req-123_ABC"


def test_invalid_client_request_id_is_regenerated():
    client = TestClient(app)
    response = client.get("/api/health", headers={"X-Request-ID": "bad!id<script>"})
    request_id = response.headers.get("X-Request-ID")
    assert request_id != "bad!id<script>"
    assert _SAFE_PATTERN.match(request_id)


def test_too_long_request_id_is_regenerated():
    client = TestClient(app)
    too_long = "a" * 65
    response = client.get("/api/health", headers={"X-Request-ID": too_long})
    request_id = response.headers.get("X-Request-ID")
    assert request_id != too_long
    assert _SAFE_PATTERN.match(request_id)


def test_error_response_contains_request_id():
    client = TestClient(app)
    response = client.post(
        "/api/ai/audit",
        json={"content": "   ", "contentType": "article", "attachments": []},
        headers={"X-Request-ID": "err-req-1"},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["requestId"] == "err-req-1"
    assert response.headers.get("X-Request-ID") == "err-req-1"


def test_validation_error_contains_request_id():
    client = TestClient(app)
    response = client.post(
        "/api/ai/polish", json={"content": "内容", "level": "super"}
    )
    assert response.status_code == 422
    assert "requestId" in response.json()


def test_unhandled_error_is_safe_and_has_request_id():
    class ExplodingProvider(LLMProvider):
        name = "exploding"

        async def complete(self, *, system, user, json_mode=False, enable_thinking=None):
            raise RuntimeError("internal boom")

    set_provider(ExplodingProvider())
    client = TestClient(app, raise_server_exceptions=False)
    response = client.post("/api/ai/audit", json=AUDIT_BODY)
    assert response.status_code == 500
    body = response.json()
    assert body["detail"] == "服务器内部错误，请稍后重试"
    assert body["requestId"]
    # 堆栈与内部信息不得进入响应
    assert "internal boom" not in response.text
    assert "Traceback" not in response.text
