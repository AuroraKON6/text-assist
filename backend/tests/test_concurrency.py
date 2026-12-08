import asyncio

import pytest
from fastapi.testclient import TestClient

from app.llm.base import LLMBusyError, LLMError, LLMProvider
from app.llm.factory import set_provider
from app.main import app
from app.services.llm_runner import run_json_task


class TrackingProvider(LLMProvider):
    name = "tracking"

    def __init__(self, delay: float = 0.05, output: str = '{"ok": true}'):
        self.delay = delay
        self.output = output
        self.current = 0
        self.max_concurrent = 0
        self.calls = 0

    async def complete(self, *, system, user, json_mode=False, enable_thinking=None):
        self.calls += 1
        self.current += 1
        self.max_concurrent = max(self.max_concurrent, self.current)
        try:
            await asyncio.sleep(self.delay)
            return self.output
        finally:
            self.current -= 1


def _configure(monkeypatch, limit: int, queue_timeout: float):
    from app.config import get_settings

    monkeypatch.setenv("LLM_MAX_CONCURRENCY", str(limit))
    monkeypatch.setenv("LLM_QUEUE_TIMEOUT_SECONDS", str(queue_timeout))
    get_settings.cache_clear()


def test_max_concurrency_not_exceeded(monkeypatch):
    _configure(monkeypatch, limit=2, queue_timeout=10)
    provider = TrackingProvider(delay=0.05)

    async def run():
        await asyncio.gather(
            *(run_json_task(provider, task="audit", user_prompt="x") for _ in range(4))
        )

    asyncio.run(run())
    assert provider.max_concurrent == 2
    assert provider.calls == 4


def test_queue_timeout_does_not_call_provider(monkeypatch):
    _configure(monkeypatch, limit=1, queue_timeout=0.2)

    class BlockingProvider(LLMProvider):
        name = "blocking"

        def __init__(self):
            self.calls = 0
            self.release = None

        async def complete(self, *, system, user, json_mode=False, enable_thinking=None):
            self.calls += 1
            self.release = asyncio.Event()
            await self.release.wait()
            return '{"ok": true}'

    provider = BlockingProvider()

    async def run():
        first = asyncio.create_task(run_json_task(provider, task="audit", user_prompt="x"))
        await asyncio.sleep(0.05)  # 确保第一个任务持有信号量
        with pytest.raises(LLMBusyError):
            await run_json_task(provider, task="polish", user_prompt="y")
        if provider.release is not None:
            provider.release.set()
        await first

    asyncio.run(run())
    assert provider.calls == 1  # 排队超时的任务未调用模型


def test_queue_timeout_returns_503(monkeypatch):
    class BusyProvider(LLMProvider):
        name = "busy"

        async def complete(self, *, system, user, json_mode=False, enable_thinking=None):
            raise LLMBusyError("当前使用人数较多，请稍后重试。")

    set_provider(BusyProvider())
    client = TestClient(app)
    response = client.post(
        "/api/ai/audit",
        json={"content": "这是一段普通稿件。", "contentType": "article", "attachments": []},
    )
    assert response.status_code == 503
    assert response.json()["detail"] == "当前使用人数较多，请稍后重试。"


def test_semaphore_released_after_success(monkeypatch):
    _configure(monkeypatch, limit=1, queue_timeout=5)
    provider = TrackingProvider(delay=0.01)

    async def run():
        for _ in range(3):
            await run_json_task(provider, task="audit", user_prompt="x")

    asyncio.run(run())
    assert provider.calls == 3  # limit=1 下连续成功，说明信号量正确释放


def test_semaphore_released_after_provider_error(monkeypatch):
    _configure(monkeypatch, limit=1, queue_timeout=5)

    class FailingProvider(LLMProvider):
        name = "failing"

        def __init__(self):
            self.calls = 0

        async def complete(self, *, system, user, json_mode=False, enable_thinking=None):
            self.calls += 1
            if self.calls == 1:
                raise LLMError("模型服务拒绝了请求，请检查模型配置")
            return '{"ok": true}'

    provider = FailingProvider()

    async def run():
        with pytest.raises(LLMError):
            await run_json_task(provider, task="audit", user_prompt="x")
        # 异常后信号量仍应释放，下一个任务可以执行
        await run_json_task(provider, task="audit", user_prompt="x")

    asyncio.run(run())
    assert provider.calls == 2


def test_repair_does_not_deadlock(monkeypatch):
    _configure(monkeypatch, limit=1, queue_timeout=2)

    class RepairProvider(LLMProvider):
        name = "repair"

        def __init__(self):
            self.calls = 0

        async def complete(self, *, system, user, json_mode=False, enable_thinking=None):
            self.calls += 1
            if self.calls == 1:
                return "这不是JSON"
            return '{"ok": true}'

    provider = RepairProvider()

    async def run():
        return await asyncio.wait_for(
            run_json_task(provider, task="audit", user_prompt="x"), timeout=5
        )

    data = asyncio.run(run())
    assert data == {"ok": True}
    assert provider.calls == 2  # repair 复用同一信号量槽位，无死锁


def test_shared_limit_across_tasks(monkeypatch):
    _configure(monkeypatch, limit=2, queue_timeout=10)
    provider = TrackingProvider(delay=0.05)
    tasks = ["audit", "polish", "adapt", "audit"]

    async def run():
        await asyncio.gather(
            *(run_json_task(provider, task=name, user_prompt="x") for name in tasks)
        )

    asyncio.run(run())
    assert provider.max_concurrent == 2  # audit/polish/adapt 共用同一限制
