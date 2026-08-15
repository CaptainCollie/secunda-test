from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest

from test_a.domain.entities import Payment
from test_a.domain.enums import Currency, PaymentStatus
from test_a.infrastructure.services.webhook import HttpWebhookSender, WebhookError


class FakeResponse:
    def __init__(self, status_code: int, text: str = "") -> None:
        self.status_code = status_code
        self.text = text

    @property
    def is_error(self) -> bool:
        return self.status_code >= 400


class FakeHttpClient:
    def __init__(self, response: FakeResponse) -> None:
        self._response = response
        self.posts: list[tuple[str, dict, float]] = []

    async def __aenter__(self) -> FakeHttpClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        pass

    async def post(self, url: str, json: dict, timeout: float) -> FakeResponse:
        self.posts.append((url, json, timeout))
        return self._response


def make_payment(
    *,
    created_at: datetime | None = None,
    processed_at: datetime | None = None,
) -> Payment:
    return Payment(
        amount=Decimal("100.00"),
        currency=Currency.RUB,
        description="desc",
        metadata={},
        idempotency_key="key",
        webhook_url="http://example.com/hook",
        created_at=created_at,
        processed_at=processed_at,
    )


async def test_send_posts_full_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeHttpClient(FakeResponse(200))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client)
    payment = make_payment(
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        processed_at=datetime(2026, 1, 2, tzinfo=UTC),
    )
    payment.status = PaymentStatus.SUCCEEDED
    sender = HttpWebhookSender(timeout=5.0)

    await sender.send(payment)

    url, payload, timeout = client.posts[0]
    assert url == payment.webhook_url
    assert timeout == 5.0
    assert payload == {
        "payment_id": str(payment.id),
        "status": "succeeded",
        "amount": "100.00",
        "currency": "RUB",
        "created_at": "2026-01-01T00:00:00+00:00",
        "processed_at": "2026-01-02T00:00:00+00:00",
    }


async def test_send_omits_missing_timestamps(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeHttpClient(FakeResponse(200))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client)

    await HttpWebhookSender(timeout=5.0).send(make_payment())

    payload = client.posts[0][1]
    assert payload["created_at"] is None
    assert payload["processed_at"] is None


async def test_send_raises_on_error_status(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeHttpClient(FakeResponse(500, "boom"))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client)

    with pytest.raises(WebhookError, match="500"):
        await HttpWebhookSender(timeout=5.0).send(make_payment())
