from collections.abc import Callable

from test_a.domain.events import PaymentCreatedEvent
from test_a.domain.ports import Clock, EventPublisher, UnitOfWork


class OutboxRelayUseCase:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        publisher: EventPublisher,
        clock: Clock,
        batch_size: int,
    ) -> None:
        self._uow_factory = uow_factory
        self._publisher = publisher
        self._clock = clock
        self._batch_size = batch_size

    async def publish_pending(self) -> int:
        async with self._uow_factory() as uow:
            rows = await uow.outbox.unpublished(self._batch_size)
            for row in rows:
                event = PaymentCreatedEvent(
                    event_id=row.event_id,
                    aggregate_id=row.aggregate_id,
                    event_type=row.event_type,
                    aggregate_type=row.aggregate_type,
                )
                await self._publisher.publish(event)
                await uow.outbox.mark_published(row, self._clock.now())
            if rows:
                await uow.commit()
            return len(rows)
