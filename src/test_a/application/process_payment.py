from collections.abc import Callable
from uuid import UUID

from test_a.domain.enums import PaymentStatus
from test_a.domain.ports import Clock, GatewayClient, UnitOfWork, WebhookSender


class ProcessPaymentUseCase:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        gateway: GatewayClient,
        webhook_sender: WebhookSender,
        clock: Clock,
    ) -> None:
        self._uow_factory = uow_factory
        self._gateway = gateway
        self._webhook_sender = webhook_sender
        self._clock = clock

    async def process(self, payment_id: UUID) -> None:
        async with self._uow_factory() as uow:
            payment = await uow.payments.get(payment_id)
            if payment is None:
                return
            if payment.webhook_sent_at is not None:
                return

            if payment.status == PaymentStatus.PENDING:
                payment.status = await self._gateway.process(payment)
                payment.processed_at = self._clock.now()
                await uow.payments.update(payment)
                await uow.commit()

            await self._webhook_sender.send(payment)
            payment.webhook_sent_at = self._clock.now()
            await uow.payments.update(payment)
            await uow.commit()
