from datetime import UTC, datetime
from uuid import UUID

from test_a.domain.entities import OutboxRow, Payment
from test_a.domain.enums import PaymentStatus
from test_a.domain.events import PaymentCreatedEvent
from test_a.domain.exceptions import DuplicateKeyError

FIXED_NOW = datetime(2026, 1, 1, tzinfo=UTC)


class FakePaymentRepository:
    def __init__(self) -> None:
        self._payments: dict[UUID, Payment] = {}
        self._by_key: dict[str, Payment] = {}

    async def add(self, payment: Payment) -> Payment:
        if payment.idempotency_key in self._by_key:
            raise DuplicateKeyError()
        payment.created_at = FIXED_NOW
        self._payments[payment.id] = payment
        self._by_key[payment.idempotency_key] = payment
        return payment

    async def get(self, payment_id: UUID) -> Payment | None:
        stored = self._payments.get(payment_id)
        if stored is None:
            return None
        return Payment(
            id=stored.id,
            amount=stored.amount,
            currency=stored.currency,
            description=stored.description,
            metadata=stored.metadata,
            status=stored.status,
            idempotency_key=stored.idempotency_key,
            webhook_url=stored.webhook_url,
            created_at=stored.created_at,
            processed_at=stored.processed_at,
            webhook_sent_at=stored.webhook_sent_at,
        )

    async def get_by_idempotency_key(self, idempotency_key: str) -> Payment | None:
        stored = self._by_key.get(idempotency_key)
        return await self.get(stored.id) if stored else None

    async def update(self, payment: Payment) -> Payment:
        self._payments[payment.id] = payment
        self._by_key[payment.idempotency_key] = payment
        return payment


class FakeOutboxRepository:
    def __init__(self) -> None:
        self._rows: list[OutboxRow] = []
        self._next_id = 1

    @property
    def rows(self) -> list[OutboxRow]:
        return self._rows

    async def add(self, row: OutboxRow) -> OutboxRow:
        row.id = self._next_id
        self._next_id += 1
        row.created_at = FIXED_NOW
        self._rows.append(row)
        return row

    async def unpublished(self, limit: int) -> list[OutboxRow]:
        return [row for row in self._rows if row.published_at is None][:limit]

    async def mark_published(self, row: OutboxRow, published_at: datetime) -> None:
        row.published_at = published_at


class FakeUnitOfWork:
    def __init__(self) -> None:
        self.payments = FakePaymentRepository()
        self.outbox = FakeOutboxRepository()
        self.committed = False
        self.rolled_back = False

    async def __aenter__(self) -> FakeUnitOfWork:
        return self

    async def __aexit__(self, *args: object) -> None:
        pass

    async def commit(self) -> None:
        self.committed = True

    async def rollback(self) -> None:
        self.rolled_back = True


class FakeGateway:
    def __init__(self, result: PaymentStatus = PaymentStatus.SUCCEEDED) -> None:
        self._result = result
        self.calls = 0

    async def process(self, payment: Payment) -> PaymentStatus:
        self.calls += 1
        return self._result


class FakeWebhookSender:
    def __init__(self, failures: int = 0) -> None:
        self._failures = failures
        self.calls = 0

    async def send(self, payment: Payment) -> None:
        self.calls += 1
        if self.calls <= self._failures:
            raise RuntimeError("webhook failed")


class FakeClock:
    def now(self) -> datetime:
        return FIXED_NOW


class FakeEventPublisher:
    def __init__(self) -> None:
        self.events: list[PaymentCreatedEvent] = []

    async def publish(self, event: PaymentCreatedEvent) -> None:
        self.events.append(event)
