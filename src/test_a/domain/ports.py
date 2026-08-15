from datetime import datetime
from typing import Protocol
from uuid import UUID

from test_a.domain.entities import OutboxRow, Payment
from test_a.domain.enums import PaymentStatus
from test_a.domain.events import PaymentCreatedEvent


class PaymentRepository(Protocol):
    async def add(self, payment: Payment) -> Payment: ...

    async def get(self, payment_id: UUID) -> Payment | None: ...

    async def get_by_idempotency_key(self, idempotency_key: str) -> Payment | None: ...

    async def update(self, payment: Payment) -> Payment: ...


class OutboxRepository(Protocol):
    async def add(self, row: OutboxRow) -> OutboxRow: ...

    async def unpublished(self, limit: int) -> list[OutboxRow]: ...

    async def mark_published(self, row: OutboxRow, published_at: datetime) -> None: ...


class UnitOfWork(Protocol):
    @property
    def payments(self) -> PaymentRepository: ...

    @property
    def outbox(self) -> OutboxRepository: ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...

    async def __aenter__(self) -> UnitOfWork: ...

    async def __aexit__(self, *args: object) -> None: ...


class GatewayClient(Protocol):
    async def process(self, payment: Payment) -> PaymentStatus: ...


class WebhookSender(Protocol):
    async def send(self, payment: Payment) -> None: ...


class Clock(Protocol):
    def now(self) -> datetime: ...


class EventPublisher(Protocol):
    async def publish(self, event: PaymentCreatedEvent) -> None: ...
