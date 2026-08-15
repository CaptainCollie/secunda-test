import asyncio
import contextlib
import logging

from faststream.rabbit import RabbitBroker

from test_a.application.outbox_relay import OutboxRelayUseCase
from test_a.core.config import Settings
from test_a.infrastructure.messaging.topology import (
    PAYMENTS_NEW,
    payments_exchange,
    payments_new_queue,
)

logger = logging.getLogger(__name__)


class OutboxRelayRunner:
    def __init__(
        self,
        broker: RabbitBroker,
        use_case: OutboxRelayUseCase,
        settings: Settings,
    ) -> None:
        self._broker = broker
        self._use_case = use_case
        self._settings = settings
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        await self._broker.connect()
        exchange = await self._broker.declare_exchange(payments_exchange)
        queue = await self._broker.declare_queue(payments_new_queue)
        await queue.bind(exchange, routing_key=PAYMENTS_NEW)

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        await self._broker.stop()

    def start_task(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        while True:
            try:
                await self._use_case.publish_pending()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("outbox relay iteration failed")
            await asyncio.sleep(self._settings.outbox_poll_interval)
