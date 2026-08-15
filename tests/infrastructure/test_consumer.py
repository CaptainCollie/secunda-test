from typing import Any
from uuid import UUID, uuid4

import pytest

import test_a.infrastructure.messaging.consumer as consumer_module
from test_a.infrastructure.messaging.consumer import PaymentCreatedMessage


def make_event() -> PaymentCreatedMessage:
    return PaymentCreatedMessage(
        event_id=uuid4(),
        event_type="payment.created",
        aggregate_id=uuid4(),
    )


class FakeProcessUseCase:
    def __init__(self) -> None:
        self.processed: list[UUID] = []

    async def process(self, payment_id: UUID) -> None:
        self.processed.append(payment_id)


async def test_on_payment_created_delegates_to_process_use_case(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_case = FakeProcessUseCase()
    records: list[tuple[Any, dict]] = []

    async def fake_retry(
        func,
        attempts: int,
        base_delay: float,
        backoff_factor: float,
        **kwargs: object,
    ) -> object:
        records.append((func, {"attempts": attempts, **kwargs}))
        return await func(**kwargs)

    monkeypatch.setattr(consumer_module, "process_use_case", use_case)
    monkeypatch.setattr(consumer_module, "retry_async", fake_retry)
    event = make_event()

    await consumer_module.on_payment_created(event)

    assert use_case.processed == [event.aggregate_id]
    func, kwargs = records[0]
    assert func.__self__ is use_case
    assert kwargs["payment_id"] == event.aggregate_id
    assert kwargs["attempts"] == consumer_module.settings.retry_attempts


async def test_on_payment_created_reraises_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingProcessUseCase:
        async def process(self, payment_id) -> None:
            raise RuntimeError("boom")

    async def fake_retry(
        func,
        attempts: int,
        base_delay: float,
        backoff_factor: float,
        **kwargs: object,
    ) -> object:
        return await func(**kwargs)

    monkeypatch.setattr(consumer_module, "process_use_case", FailingProcessUseCase())
    monkeypatch.setattr(consumer_module, "retry_async", fake_retry)

    with pytest.raises(RuntimeError, match="boom"):
        await consumer_module.on_payment_created(make_event())


async def test_on_dead_letter_logs_without_raising() -> None:
    await consumer_module.on_dead_letter({"routing_key": "payments.dead", "body": {}})


async def test_main_runs_faststream(monkeypatch: pytest.MonkeyPatch) -> None:
    ran = False

    class FakeFastStream:
        def __init__(self, broker: object) -> None:
            self.broker = broker

        async def run(self) -> None:
            nonlocal ran
            ran = True

    monkeypatch.setattr(consumer_module, "FastStream", FakeFastStream)
    captured: list = []

    def fake_run(coro) -> object:
        captured.append(coro)
        return coro

    monkeypatch.setattr(consumer_module.asyncio, "run", fake_run)

    consumer_module.main()

    assert len(captured) == 1
    await captured[0]
    assert ran is True
