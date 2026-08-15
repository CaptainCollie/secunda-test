from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from test_a.domain.enums import Currency, PaymentStatus


@dataclass
class Payment:
    amount: Decimal
    currency: Currency
    description: str
    metadata: dict
    idempotency_key: str
    webhook_url: str
    id: UUID = field(default_factory=uuid4)
    status: PaymentStatus = PaymentStatus.PENDING
    created_at: datetime | None = None
    processed_at: datetime | None = None
    webhook_sent_at: datetime | None = None


@dataclass
class OutboxRow:
    aggregate_id: UUID
    id: int | None = None
    event_id: UUID = field(default_factory=uuid4)
    aggregate_type: str = "payment"
    event_type: str = "payment.created"
    payload: dict = field(default_factory=dict)
    created_at: datetime | None = None
    published_at: datetime | None = None
