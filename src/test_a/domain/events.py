from dataclasses import dataclass
from uuid import UUID


@dataclass
class PaymentCreatedEvent:
    event_id: UUID
    aggregate_id: UUID
    event_type: str = "payment.created"
    aggregate_type: str = "payment"
