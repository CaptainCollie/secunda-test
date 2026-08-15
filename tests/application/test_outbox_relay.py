from uuid import uuid4

from test_a.application.outbox_relay import OutboxRelayUseCase
from test_a.domain.entities import OutboxRow
from tests.application.fakes import FakeClock, FakeEventPublisher, FakeUnitOfWork


async def test_relay_publishes_all_unpublished_rows() -> None:
    uow = FakeUnitOfWork()
    await uow.outbox.add(OutboxRow(aggregate_id=uuid4()))
    await uow.outbox.add(OutboxRow(aggregate_id=uuid4()))
    publisher = FakeEventPublisher()
    use_case = OutboxRelayUseCase(lambda: uow, publisher, FakeClock(), batch_size=10)

    published = await use_case.publish_pending()

    assert published == 2
    assert len(publisher.events) == 2
    assert publisher.events[0].aggregate_id == uow.outbox.rows[0].aggregate_id
    assert publisher.events[1].event_type == "payment.created"
    assert uow.outbox.rows[0].published_at is not None
    assert uow.outbox.rows[1].published_at is not None
    assert uow.committed is True


async def test_relay_honors_batch_limit() -> None:
    uow = FakeUnitOfWork()
    await uow.outbox.add(OutboxRow(aggregate_id=uuid4()))
    await uow.outbox.add(OutboxRow(aggregate_id=uuid4()))
    await uow.outbox.add(OutboxRow(aggregate_id=uuid4()))
    publisher = FakeEventPublisher()
    use_case = OutboxRelayUseCase(lambda: uow, publisher, FakeClock(), batch_size=2)

    published = await use_case.publish_pending()

    assert published == 2
    assert len(publisher.events) == 2
    assert uow.outbox.rows[2].published_at is None


async def test_relay_with_nothing_pending_commits_nothing() -> None:
    uow = FakeUnitOfWork()
    publisher = FakeEventPublisher()
    use_case = OutboxRelayUseCase(lambda: uow, publisher, FakeClock(), batch_size=10)

    published = await use_case.publish_pending()

    assert published == 0
    assert publisher.events == []
    assert uow.committed is False
