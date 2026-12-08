import pytest

from app.cors_policy import CorsConfigError, parse_cors_origins


def test_development_parses_configured_origins():
    origins = parse_cors_origins("development", "http://a.test, http://b.test")
    assert origins == ["http://a.test", "http://b.test"]


def test_development_empty_falls_back_to_local_defaults():
    origins = parse_cors_origins("development", "")
    assert "http://localhost:5173" in origins
    assert "http://127.0.0.1:5173" in origins


def test_production_requires_explicit_origins():
    with pytest.raises(CorsConfigError):
        parse_cors_origins("production", "")


def test_production_forbids_wildcard():
    with pytest.raises(CorsConfigError):
        parse_cors_origins("production", "*")


def test_production_accepts_real_frontend_domain():
    origins = parse_cors_origins("production", "https://edit.example.com")
    assert origins == ["https://edit.example.com"]


def test_app_starts_with_default_config():
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    response = client.get(
        "/api/health", headers={"Origin": "http://localhost:5173"}
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_unknown_origin_not_reflected():
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    response = client.get("/api/health", headers={"Origin": "https://evil.test"})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers
