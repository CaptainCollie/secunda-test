from typing import cast
from uuid import uuid4

from faststream.rabbit import RabbitBroker

from test_a.domain.events import PaymentCreatedEvent
from test_a.infrastructure.messaging.publisher import RabbitEventPublisher
from test_a.infrastructure.messaging.topology import PAYMENTS_NEW, payments_exchange


class FakeBroker:
    def __init__(self) -> None:
        self.messages: list[tuple[dict, object, str]] = []

    async def publish(self, message: dict, exchange: object, routing_key: str) -> None:
        self.messages.append((message, exchange, routing_key))


async def test_publish_sends_event_message() -> None:
    broker = FakeBroker()
    publisher = RabbitEventPublisher(cast(RabbitBroker, broker))
    event = PaymentCreatedEvent(event_id=uuid4(), aggregate_id=uuid4())

    await publisher.publish(event)

    message, exchange, routing_key = broker.messages[0]
    assert message == {
        "event_id": str(event.event_id),
        "event_type": event.event_type,
        "aggregate_id": str(event.aggregate_id),
    }
    assert exchange is payments_exchange
    assert routing_key == PAYMENTS_NEW
