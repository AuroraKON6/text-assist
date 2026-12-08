import os

import pytest

os.environ.setdefault("USE_MOCK_LLM", "true")


@pytest.fixture(autouse=True)
def _reset_state():
    from app.config import get_settings
    from app.llm.factory import reset_provider
    from app.services import llm_runner

    get_settings.cache_clear()
    reset_provider()
    llm_runner.reset_concurrency()
    yield
    get_settings.cache_clear()
    reset_provider()
    llm_runner.reset_concurrency()


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("USE_MOCK_LLM", "true")
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.llm.factory import reset_provider

    get_settings.cache_clear()
    reset_provider()
    from app.main import app

    return TestClient(app)
