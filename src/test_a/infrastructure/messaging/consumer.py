import asyncio
import logging
from uuid import UUID

from faststream import FastStream
from faststream.rabbit import RabbitBroker
from pydantic import BaseModel

from test_a.bootstrap import build_process_payment_use_case
from test_a.core.config import get_settings
from test_a.core.retry import retry_async
from test_a.infrastructure.messaging.topology import (
    dead_queue,
    dlx_exchange,
    payments_exchange,
    payments_new_queue,
)

logger = logging.getLogger(__name__)

settings = get_settings()
broker = RabbitBroker(settings.rabbitmq_url)
process_use_case = build_process_payment_use_case(settings)


class PaymentCreatedMessage(BaseModel):
    event_id: UUID
    event_type: str
    aggregate_id: UUID


async def handle_payment_created(event: PaymentCreatedMessage) -> None:
    await retry_async(
        process_use_case.process,
        attempts=settings.retry_attempts,
        base_delay=settings.retry_base_delay,
        backoff_factor=settings.retry_backoff_factor,
        payment_id=event.aggregate_id,
    )


@broker.subscriber(payments_new_queue, payments_exchange)
async def on_payment_created(event: PaymentCreatedMessage) -> None:
    logger.info("received payment.created for %s", event.aggregate_id)
    await handle_payment_created(event)


@broker.subscriber(dead_queue, dlx_exchange)
async def on_dead_letter(msg: dict) -> None:
    logger.error("message dead-lettered: %s", msg)


def main() -> None:
    asyncio.run(FastStream(broker).run())
