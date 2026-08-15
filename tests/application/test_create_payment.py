from decimal import Decimal

import pytest

from test_a.application.create_payment import CreatePaymentUseCase
from test_a.domain.entities import Payment
from test_a.domain.enums import Currency, PaymentStatus
from test_a.domain.exceptions import DuplicateKeyError, IdempotencyConflictError
from tests.application.fakes import FakePaymentRepository, FakeUnitOfWork


async def test_create_payment_creates_payment_and_outbox_row() -> None:
    uow = FakeUnitOfWork()
    use_case = CreatePaymentUseCase(lambda: uow)

    payment = await use_case.create(
        idempotency_key="key-1",
        amount=Decimal("100.00"),
        currency=Currency.RUB,
        description="desc",
        metadata={"customer_id": 42},
        webhook_url="http://example.com/hook",
    )

    assert payment.id is not None
    assert payment.status == PaymentStatus.PENDING
    assert payment.created_at is not None
    assert uow.committed is True
    assert uow.rolled_back is False
    assert len(uow.outbox.rows) == 1
    assert uow.outbox.rows[0].aggregate_id == payment.id
    assert uow.outbox.rows[0].event_type == "payment.created"


async def test_create_payment_duplicate_idempotency_key_returns_existing() -> None:
    uow = FakeUnitOfWork()
    use_case = CreatePaymentUseCase(lambda: uow)

    first = await use_case.create(
        idempotency_key="dup",
        amount=Decimal("10.00"),
        currency=Currency.USD,
        description="first",
        metadata={},
        webhook_url="http://example.com/hook",
    )

    uow.committed = False
    second = await use_case.create(
        idempotency_key="dup",
        amount=Decimal("999.00"),
        currency=Currency.EUR,
        description="different body",
        metadata={},
        webhook_url="http://example.com/other",
    )

    assert second.id == first.id
    assert second.amount == first.amount
    assert second.currency == first.currency
    assert uow.rolled_back is True
    assert len(uow.outbox.rows) == 1


async def test_create_payment_conflict_when_existing_missing() -> None:
    class ConflictRepo(FakePaymentRepository):
        async def add(self, payment: Payment) -> Payment:
            raise DuplicateKeyError()

        async def get_by_idempotency_key(self, idempotency_key: str) -> Payment | None:
            return None

    uow = FakeUnitOfWork()
    uow.payments = ConflictRepo()
    use_case = CreatePaymentUseCase(lambda: uow)

    with pytest.raises(IdempotencyConflictError):
        await use_case.create(
            idempotency_key="key-1",
            amount=Decimal("10.00"),
            currency=Currency.RUB,
            description="desc",
            metadata={},
            webhook_url="http://example.com/hook",
        )
