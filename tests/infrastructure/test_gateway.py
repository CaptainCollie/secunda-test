import asyncio
import random
from decimal import Decimal

import pytest

from test_a.core.config import Settings
from test_a.domain.entities import Payment
from test_a.domain.enums import Currency, PaymentStatus
from test_a.infrastructure.services.gateway import EmulatedGateway


def make_settings() -> Settings:
    return Settings(gateway_min_delay=2.0, gateway_max_delay=5.0, gateway_success_rate=0.9)


def make_payment() -> Payment:
    return Payment(
        amount=Decimal("100.00"),
        currency=Currency.RUB,
        description="desc",
        metadata={},
        idempotency_key="key",
        webhook_url="http://example.com/hook",
    )


async def test_gateway_returns_succeeded(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_sleep(*args: object, **kwargs: object) -> None:
        pass

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    monkeypatch.setattr(random, "uniform", lambda min_, max_: 3.0)
    monkeypatch.setattr(random, "random", lambda: 0.5)

    result = await EmulatedGateway(make_settings()).process(make_payment())

    assert result == PaymentStatus.SUCCEEDED


async def test_gateway_returns_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_sleep(*args: object, **kwargs: object) -> None:
        pass

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    monkeypatch.setattr(random, "uniform", lambda min_, max_: 3.0)
    monkeypatch.setattr(random, "random", lambda: 1.0)

    result = await EmulatedGateway(make_settings()).process(make_payment())

    assert result == PaymentStatus.FAILED
