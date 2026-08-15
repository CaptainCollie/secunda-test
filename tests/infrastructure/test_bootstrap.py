from typing import cast

from faststream.rabbit import RabbitBroker

from test_a.application.create_payment import CreatePaymentUseCase
from test_a.application.get_payment import GetPaymentUseCase
from test_a.application.outbox_relay import OutboxRelayUseCase
from test_a.application.process_payment import ProcessPaymentUseCase
from test_a.bootstrap import (
    build_create_payment_use_case,
    build_get_payment_use_case,
    build_process_payment_use_case,
    build_relay_use_case,
    build_uow_factory,
)
from test_a.core.config import Settings
from test_a.infrastructure.persistence.repositories import SqlAlchemyUnitOfWork


def test_build_uow_factory() -> None:
    uow = build_uow_factory()()

    assert isinstance(uow, SqlAlchemyUnitOfWork)


def test_build_create_payment_use_case() -> None:
    assert isinstance(build_create_payment_use_case(), CreatePaymentUseCase)


def test_build_get_payment_use_case() -> None:
    assert isinstance(build_get_payment_use_case(), GetPaymentUseCase)


def test_build_process_payment_use_case() -> None:
    assert isinstance(build_process_payment_use_case(Settings()), ProcessPaymentUseCase)


def test_build_relay_use_case() -> None:
    use_case = build_relay_use_case(cast(RabbitBroker, object()), Settings())

    assert isinstance(use_case, OutboxRelayUseCase)
