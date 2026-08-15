from faststream.rabbit import RabbitBroker

from test_a.domain.events import PaymentCreatedEvent
from test_a.infrastructure.messaging.topology import PAYMENTS_NEW, payments_exchange


class RabbitEventPublisher:
    def __init__(self, broker: RabbitBroker) -> None:
        self._broker = broker

    async def publish(self, event: PaymentCreatedEvent) -> None:
        message = {
            "event_id": str(event.event_id),
            "event_type": event.event_type,
            "aggregate_id": str(event.aggregate_id),
        }
        await self._broker.publish(
            message,
            exchange=payments_exchange,
            routing_key=PAYMENTS_NEW,
        )
