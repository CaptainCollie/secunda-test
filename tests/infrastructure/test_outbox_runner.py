import asyncio
from typing import cast

import pytest
from faststream.rabbit import RabbitBroker

from test_a.application.outbox_relay import OutboxRelayUseCase
from test_a.core.config import Settings
from test_a.infrastructure.messaging.topology import PAYMENTS_NEW, payments_exchange
from test_a.infrastructure.services.outbox_runner import OutboxRelayRunner


class FakeQueue:
    def __init__(self) -> None:
        self.bindings: list[tuple[object, str]] = []

    async def bind(self, exchange: object, routing_key: str) -> None:
        self.bindings.append((exchange, routing_key))


class FakeBroker:
    def __init__(self) -> None:
        self.queue = FakeQueue()
        self.connect_calls = 0
        self.declared_exchanges: list[object] = []
        self.stopped = False

    async def connect(self) -> None:
        self.connect_calls += 1

    async def declare_exchange(self, exchange: object) -> object:
        self.declared_exchanges.append(exchange)
        return exchange

    async def declare_queue(self, queue: object) -> FakeQueue:
        return self.queue

    async def stop(self) -> None:
        self.stopped = True


class FakeRelay:
    def __init__(self, failures: int = 0) -> None:
        self._failures = failures
        self.calls = 0

    async def publish_pending(self) -> int:
        self.calls += 1
        if self.calls <= self._failures:
            raise RuntimeError("boom")
        return 1


class CancellingRelay:
    def __init__(self) -> None:
        self.calls = 0

    async def publish_pending(self) -> int:
        self.calls += 1
        raise asyncio.CancelledError


def make_runner(
    broker: FakeBroker,
    relay: object,
    settings: Settings,
) -> OutboxRelayRunner:
    return OutboxRelayRunner(
        cast(RabbitBroker, broker),
        cast(OutboxRelayUseCase, relay),
        settings,
    )


async def test_start_declares_topology() -> None:
    broker = FakeBroker()
    runner = make_runner(broker, FakeRelay(), Settings())

    await runner.start()

    assert broker.connect_calls == 1
    assert broker.declared_exchanges == [payments_exchange]
    assert broker.queue.bindings == [(payments_exchange, PAYMENTS_NEW)]


async def test_stop_without_task_only_stops_broker() -> None:
    broker = FakeBroker()
    runner = make_runner(broker, FakeRelay(), Settings())

    await runner.start()
    await runner.stop()

    assert broker.stopped is True


async def test_task_publishes_pending_and_stops_on_cancel() -> None:
    broker = FakeBroker()
    relay = FakeRelay()
    runner = make_runner(broker, relay, Settings(outbox_poll_interval=0.01))
    await runner.start()

    runner.start_task()
    await asyncio.sleep(0.05)
    assert relay.calls >= 1

    await runner.stop()
    assert broker.stopped is True


async def test_task_logs_and_continues_after_failure(caplog: pytest.LogCaptureFixture) -> None:
    broker = FakeBroker()
    relay = FakeRelay(failures=1)
    runner = make_runner(broker, relay, Settings(outbox_poll_interval=0.01))
    await runner.start()

    runner.start_task()
    await asyncio.sleep(0.05)
    await runner.stop()

    assert relay.calls >= 2
    assert "outbox relay iteration failed" in caplog.text


async def test_task_propagates_cancellation() -> None:
    broker = FakeBroker()
    relay = CancellingRelay()
    runner = make_runner(broker, relay, Settings(outbox_poll_interval=0.01))
    await runner.start()

    runner.start_task()
    await asyncio.sleep(0.05)

    assert relay.calls == 1
    assert runner._task is not None and runner._task.cancelled()

    await runner.stop()
    assert broker.stopped is True
