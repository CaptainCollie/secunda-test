from collections.abc import Callable
from decimal import Decimal
from uuid import uuid4

from test_a.domain.entities import OutboxRow, Payment
from test_a.domain.enums import Currency
from test_a.domain.events import PaymentCreatedEvent
from test_a.domain.exceptions import DuplicateKeyError, IdempotencyConflictError
from test_a.domain.ports import UnitOfWork


class CreatePaymentUseCase:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    async def create(
        self,
        *,
        idempotency_key: str,
        amount: Decimal,
        currency: Currency,
        description: str,
        metadata: dict,
        webhook_url: str,
    ) -> Payment:
        payment = Payment(
            amount=amount,
            currency=currency,
            description=description,
            metadata=metadata,
            idempotency_key=idempotency_key,
            webhook_url=webhook_url,
        )
        event = PaymentCreatedEvent(event_id=uuid4(), aggregate_id=payment.id)
        outbox_row = OutboxRow(
            aggregate_id=payment.id,
            event_id=event.event_id,
            aggregate_type=event.aggregate_type,
            event_type=event.event_type,
        )
        async with self._uow_factory() as uow:
            try:
                await uow.payments.add(payment)
                await uow.outbox.add(outbox_row)
                await uow.commit()
            except DuplicateKeyError:
                await uow.rollback()
                existing = await uow.payments.get_by_idempotency_key(idempotency_key)
                if existing is None:
                    raise IdempotencyConflictError from None
                return existing
        return payment
