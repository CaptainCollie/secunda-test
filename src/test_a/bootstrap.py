from collections.abc import Callable

from faststream.rabbit import RabbitBroker

import test_a.infrastructure.persistence.session as session_module
from test_a.application.create_payment import CreatePaymentUseCase
from test_a.application.get_payment import GetPaymentUseCase
from test_a.application.outbox_relay import OutboxRelayUseCase
from test_a.application.process_payment import ProcessPaymentUseCase
from test_a.core.config import Settings
from test_a.domain.ports import UnitOfWork
from test_a.infrastructure.messaging.publisher import RabbitEventPublisher
from test_a.infrastructure.persistence.repositories import SqlAlchemyUnitOfWork
from test_a.infrastructure.services.clock import UtcClock
from test_a.infrastructure.services.gateway import EmulatedGateway
from test_a.infrastructure.services.webhook import HttpWebhookSender


def build_uow_factory() -> Callable[[], UnitOfWork]:
    return lambda: SqlAlchemyUnitOfWork(session_module.async_session_factory)


def build_create_payment_use_case() -> CreatePaymentUseCase:
    return CreatePaymentUseCase(build_uow_factory())


def build_get_payment_use_case() -> GetPaymentUseCase:
    return GetPaymentUseCase(build_uow_factory())


def build_process_payment_use_case(settings: Settings) -> ProcessPaymentUseCase:
    return ProcessPaymentUseCase(
        uow_factory=build_uow_factory(),
        gateway=EmulatedGateway(settings),
        webhook_sender=HttpWebhookSender(settings.webhook_timeout),
        clock=UtcClock(),
    )


def build_relay_use_case(broker: RabbitBroker, settings: Settings) -> OutboxRelayUseCase:
    return OutboxRelayUseCase(
        uow_factory=build_uow_factory(),
        publisher=RabbitEventPublisher(broker),
        clock=UtcClock(),
        batch_size=settings.outbox_batch_size,
    )
