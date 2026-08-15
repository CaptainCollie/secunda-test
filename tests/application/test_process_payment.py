from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from test_a.application.process_payment import ProcessPaymentUseCase
from test_a.domain.entities import Payment
from test_a.domain.enums import Currency, PaymentStatus
from tests.application.fakes import (
    FIXED_NOW,
    FakeClock,
    FakeGateway,
    FakeUnitOfWork,
    FakeWebhookSender,
)


def make_payment(
    *,
    status: PaymentStatus = PaymentStatus.PENDING,
    processed_at: datetime | None = None,
    webhook_sent_at: datetime | None = None,
) -> Payment:
    return Payment(
        amount=Decimal("50.00"),
        currency=Currency.RUB,
        description="desc",
        metadata={},
        idempotency_key="key",
        webhook_url="http://example.com/hook",
        status=status,
        processed_at=processed_at,
        webhook_sent_at=webhook_sent_at,
    )


async def test_process_pending_success() -> None:
    uow = FakeUnitOfWork()
    payment = make_payment()
    await uow.payments.add(payment)
    gateway = FakeGateway(PaymentStatus.SUCCEEDED)
    webhook = FakeWebhookSender()
    use_case = ProcessPaymentUseCase(lambda: uow, gateway, webhook, FakeClock())

    await use_case.process(payment.id)

    stored = await uow.payments.get(payment.id)
    assert stored is not None
    assert stored.status == PaymentStatus.SUCCEEDED
    assert stored.processed_at == FIXED_NOW
    assert stored.webhook_sent_at == FIXED_NOW
    assert gateway.calls == 1
    assert webhook.calls == 1


async def test_process_pending_gateway_failure_sends_webhook() -> None:
    uow = FakeUnitOfWork()
    payment = make_payment()
    await uow.payments.add(payment)
    use_case = ProcessPaymentUseCase(
        lambda: uow,
        FakeGateway(PaymentStatus.FAILED),
        FakeWebhookSender(),
        FakeClock(),
    )

    await use_case.process(payment.id)

    stored = await uow.payments.get(payment.id)
    assert stored is not None
    assert stored.status == PaymentStatus.FAILED
    assert stored.processed_at is not None
    assert stored.webhook_sent_at is not None


async def test_process_skips_gateway_when_status_not_pending() -> None:
    uow = FakeUnitOfWork()
    payment = make_payment(
        status=PaymentStatus.SUCCEEDED,
        processed_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    await uow.payments.add(payment)
    gateway = FakeGateway()
    webhook = FakeWebhookSender()
    use_case = ProcessPaymentUseCase(lambda: uow, gateway, webhook, FakeClock())

    await use_case.process(payment.id)

    stored = await uow.payments.get(payment.id)
    assert stored is not None
    assert gateway.calls == 0
    assert webhook.calls == 1
    assert stored.processed_at == datetime(2026, 1, 1, tzinfo=UTC)
    assert stored.webhook_sent_at == FIXED_NOW


async def test_process_skips_everything_when_webhook_already_sent() -> None:
    uow = FakeUnitOfWork()
    payment = make_payment(
        status=PaymentStatus.SUCCEEDED,
        processed_at=datetime(2026, 1, 1, tzinfo=UTC),
        webhook_sent_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    await uow.payments.add(payment)
    gateway = FakeGateway()
    webhook = FakeWebhookSender()
    use_case = ProcessPaymentUseCase(lambda: uow, gateway, webhook, FakeClock())

    await use_case.process(payment.id)

    assert gateway.calls == 0
    assert webhook.calls == 0


async def test_process_missing_payment_is_noop() -> None:
    gateway = FakeGateway()
    webhook = FakeWebhookSender()
    use_case = ProcessPaymentUseCase(
        lambda: FakeUnitOfWork(),
        gateway,
        webhook,
        FakeClock(),
    )

    await use_case.process(uuid4())

    assert gateway.calls == 0
    assert webhook.calls == 0


async def test_process_failed_webhook_retried_without_rerunning_gateway() -> None:
    uow = FakeUnitOfWork()
    payment = make_payment()
    await uow.payments.add(payment)
    gateway = FakeGateway(PaymentStatus.SUCCEEDED)
    webhook = FakeWebhookSender(failures=1)
    use_case = ProcessPaymentUseCase(lambda: uow, gateway, webhook, FakeClock())

    with pytest.raises(RuntimeError, match="webhook failed"):
        await use_case.process(payment.id)

    stored = await uow.payments.get(payment.id)
    assert stored is not None
    assert stored.status == PaymentStatus.SUCCEEDED
    assert stored.processed_at is not None
    assert stored.webhook_sent_at is None
    assert gateway.calls == 1

    await use_case.process(payment.id)

    stored = await uow.payments.get(payment.id)
    assert stored is not None
    assert stored.webhook_sent_at == FIXED_NOW
    assert gateway.calls == 1
    assert webhook.calls == 2
