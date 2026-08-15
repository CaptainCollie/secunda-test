import asyncio
import random

from test_a.core.config import Settings
from test_a.domain.entities import Payment
from test_a.domain.enums import PaymentStatus


class EmulatedGateway:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def process(self, payment: Payment) -> PaymentStatus:
        await asyncio.sleep(
            random.uniform(self._settings.gateway_min_delay, self._settings.gateway_max_delay)
        )
        if random.random() <= self._settings.gateway_success_rate:
            return PaymentStatus.SUCCEEDED
        return PaymentStatus.FAILED
