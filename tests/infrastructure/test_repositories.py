from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from test_a.domain.entities import OutboxRow, Payment
from test_a.domain.enums import Currency, PaymentStatus
from test_a.infrastructure.persistence.repositories import SqlAlchemyUnitOfWork
from test_a.infrastructure.persistence.session import async_session_factory

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def make_payment(*, payment_id: UUID | None = None) -> Payment:
    return Payment(
        amount=Decimal("100.00"),
        currency=Currency.RUB,
        description="desc",
        metadata={"customer_id": 42},
        idempotency_key=f"key-{uuid4()}",
        webhook_url="http://example.com/hook",
        id=payment_id or uuid4(),
    )


async def test_add_persists_entity_fields(clean_db) -> None:
    async with SqlAlchemyUnitOfWork(async_session_factory) as uow:
        payment = make_payment()
        await uow.payments.add(payment)
        await uow.commit()

        stored = await uow.payments.get(payment.id)
        assert stored is not None
        assert stored.amount == Decimal("100.00")
        assert stored.currency == Currency.RUB
        assert stored.description == "desc"
        assert stored.metadata == {"customer_id": 42}
        assert stored.webhook_url == "http://example.com/hook"
        assert stored.status == PaymentStatus.PENDING


async def test_update_payment_persists_changes(clean_db) -> None:
    async with SqlAlchemyUnitOfWork(async_session_factory) as uow:
        payment = make_payment()
        await uow.payments.add(payment)
        await uow.commit()

        payment.status = PaymentStatus.SUCCEEDED
        payment.processed_at = NOW
        payment.webhook_sent_at = NOW
        await uow.payments.update(payment)
        await uow.commit()

    async with SqlAlchemyUnitOfWork(async_session_factory) as uow:
        stored = await uow.payments.get(payment.id)
        assert stored is not None
        assert stored.status == PaymentStatus.SUCCEEDED
        assert stored.processed_at == NOW
        assert stored.webhook_sent_at == NOW


async def test_update_missing_payment_is_noop(clean_db) -> None:
    async with SqlAlchemyUnitOfWork(async_session_factory) as uow:
        missing = make_payment()
        result = await uow.payments.update(missing)
        await uow.commit()

    assert result.id == missing.id
    assert result.status == PaymentStatus.PENDING


async def test_get_by_idempotency_key(clean_db) -> None:
    async with SqlAlchemyUnitOfWork(async_session_factory) as uow:
        payment = make_payment()
        await uow.payments.add(payment)
        await uow.commit()

        found = await uow.payments.get_by_idempotency_key(payment.idempotency_key)
        assert found is not None
        assert found.id == payment.id
        assert await uow.payments.get_by_idempotency_key("nope") is None


async def test_outbox_unpublished_orders_and_limits(clean_db) -> None:
    async with SqlAlchemyUnitOfWork(async_session_factory) as uow:
        first = await uow.outbox.add(OutboxRow(aggregate_id=uuid4()))
        second = await uow.outbox.add(OutboxRow(aggregate_id=uuid4()))
        await uow.commit()

        pending = await uow.outbox.unpublished(limit=1)
        assert [row.id for row in pending] == [first.id]

        await uow.outbox.mark_published(pending[0], NOW)
        await uow.commit()

        remaining = await uow.outbox.unpublished(limit=10)
        assert [row.id for row in remaining] == [second.id]
        assert remaining[0].published_at is None


async def test_mark_published_missing_row_is_noop(clean_db) -> None:
    async with SqlAlchemyUnitOfWork(async_session_factory) as uow:
        row = OutboxRow(aggregate_id=uuid4(), id=999_999)
        await uow.outbox.mark_published(row, NOW)
        await uow.commit()

    assert row.published_at == NOW
