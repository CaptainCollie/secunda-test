from collections.abc import Callable
from uuid import UUID

from test_a.domain.entities import Payment
from test_a.domain.ports import UnitOfWork


class GetPaymentUseCase:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    async def get(self, payment_id: UUID) -> Payment | None:
        async with self._uow_factory() as uow:
            return await uow.payments.get(payment_id)
