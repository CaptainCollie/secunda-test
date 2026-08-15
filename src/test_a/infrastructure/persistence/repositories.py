from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from test_a.domain.entities import OutboxRow, Payment
from test_a.domain.exceptions import DuplicateKeyError
from test_a.infrastructure.persistence.models import Outbox
from test_a.infrastructure.persistence.models import Payment as PaymentModel


class SqlAlchemyPaymentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, payment: Payment) -> Payment:
        row = PaymentModel(
            id=payment.id,
            amount=payment.amount,
            currency=payment.currency,
            description=payment.description,
            metadata_=payment.metadata,
            idempotency_key=payment.idempotency_key,
            webhook_url=payment.webhook_url,
        )
        self._session.add(row)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise DuplicateKeyError from exc
        payment.id = row.id
        payment.created_at = row.created_at
        return payment

    async def get(self, payment_id: UUID) -> Payment | None:
        row = await self._session.get(PaymentModel, payment_id)
        return self._to_domain(row) if row is not None else None

    async def get_by_idempotency_key(self, idempotency_key: str) -> Payment | None:
        result = await self._session.execute(
            select(PaymentModel).where(PaymentModel.idempotency_key == idempotency_key)
        )
        row = result.scalar_one_or_none()
        return self._to_domain(row) if row is not None else None

    async def update(self, payment: Payment) -> Payment:
        row = await self._session.get(PaymentModel, payment.id)
        if row is None:
            return payment
        row.status = payment.status
        row.processed_at = payment.processed_at
        row.webhook_sent_at = payment.webhook_sent_at
        await self._session.flush()
        return payment

    @staticmethod
    def _to_domain(row: PaymentModel) -> Payment:
        return Payment(
            id=row.id,
            amount=row.amount,
            currency=row.currency,
            description=row.description,
            metadata=row.metadata_,
            status=row.status,
            idempotency_key=row.idempotency_key,
            webhook_url=row.webhook_url,
            created_at=row.created_at,
            processed_at=row.processed_at,
            webhook_sent_at=row.webhook_sent_at,
        )


class SqlAlchemyOutboxRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, row: OutboxRow) -> OutboxRow:
        model = Outbox(
            event_id=row.event_id,
            aggregate_type=row.aggregate_type,
            aggregate_id=row.aggregate_id,
            event_type=row.event_type,
            payload=row.payload,
        )
        self._session.add(model)
        await self._session.flush()
        row.id = model.id
        row.created_at = model.created_at
        return row

    async def unpublished(self, limit: int) -> list[OutboxRow]:
        result = await self._session.execute(
            select(Outbox)
            .where(Outbox.published_at.is_(None))
            .order_by(Outbox.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return [self._to_domain(model) for model in result.scalars().all()]

    async def mark_published(self, row: OutboxRow, published_at: datetime) -> None:
        row.published_at = published_at
        model = await self._session.get(Outbox, row.id)
        if model is not None:
            model.published_at = published_at

    @staticmethod
    def _to_domain(model: Outbox) -> OutboxRow:
        return OutboxRow(
            id=model.id,
            event_id=model.event_id,
            aggregate_type=model.aggregate_type,
            aggregate_id=model.aggregate_id,
            event_type=model.event_type,
            payload=model.payload,
            created_at=model.created_at,
            published_at=model.published_at,
        )


class SqlAlchemyUnitOfWork:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def __aenter__(self) -> SqlAlchemyUnitOfWork:
        self._session = self._session_factory()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self._session.close()

    @property
    def payments(self) -> SqlAlchemyPaymentRepository:
        return SqlAlchemyPaymentRepository(self._session)

    @property
    def outbox(self) -> SqlAlchemyOutboxRepository:
        return SqlAlchemyOutboxRepository(self._session)

    async def commit(self) -> None:
        await self._session.commit()

    async def rollback(self) -> None:
        await self._session.rollback()
