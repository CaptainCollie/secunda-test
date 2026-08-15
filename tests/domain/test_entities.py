from decimal import Decimal
from uuid import UUID

from test_a.domain.entities import OutboxRow, Payment
from test_a.domain.enums import Currency, PaymentStatus
from test_a.domain.events import PaymentCreatedEvent


def make_payment() -> Payment:
    return Payment(
        amount=Decimal("10.00"),
        currency=Currency.USD,
        description="desc",
        metadata={},
        idempotency_key="key",
        webhook_url="http://example.com/hook",
    )


def test_payment_defaults() -> None:
    payment = make_payment()

    assert isinstance(payment.id, UUID)
    assert payment.status == PaymentStatus.PENDING
    assert payment.created_at is None
    assert payment.processed_at is None
    assert payment.webhook_sent_at is None


def test_payment_ids_are_unique_per_instance() -> None:
    assert make_payment().id != make_payment().id


def test_outbox_row_defaults() -> None:
    row = OutboxRow(aggregate_id=UUID(int=1))

    assert isinstance(row.event_id, UUID)
    assert row.aggregate_type == "payment"
    assert row.event_type == "payment.created"
    assert row.payload == {}
    assert row.id is None
    assert row.published_at is None


def test_payment_created_event_defaults() -> None:
    event = PaymentCreatedEvent(event_id=UUID(int=2), aggregate_id=UUID(int=3))

    assert event.event_type == "payment.created"
    assert event.aggregate_type == "payment"


def test_currency_values() -> None:
    assert [c.value for c in Currency] == ["RUB", "USD", "EUR"]


def test_payment_status_values() -> None:
    assert [s.value for s in PaymentStatus] == ["pending", "succeeded", "failed"]
