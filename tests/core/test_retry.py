import asyncio

import pytest

from test_a.core.retry import retry_async


async def test_retry_succeeds_after_transient_failures() -> None:
    attempts = 0

    async def flaky() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise TimeoutError("boom")
        return "ok"

    result = await retry_async(flaky, attempts=3, base_delay=0.01)
    assert result == "ok"
    assert attempts == 3


async def test_retry_exhausts_after_attempts() -> None:
    async def always_fail() -> None:
        raise ValueError("nope")

    with pytest.raises(ValueError, match="nope"):
        await retry_async(always_fail, attempts=3, base_delay=0.01)


async def test_retry_with_zero_attempts_raises() -> None:
    async def noop() -> None:
        pass

    with pytest.raises(AssertionError):
        await retry_async(noop, attempts=0, base_delay=0.01)


async def test_retry_backoff_delay(monkeypatch) -> None:
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    async def always_fail() -> None:
        raise ValueError("nope")

    with pytest.raises(ValueError):
        await retry_async(always_fail, attempts=3, base_delay=1.0)
    assert sleeps == [1.0, 2.0]
