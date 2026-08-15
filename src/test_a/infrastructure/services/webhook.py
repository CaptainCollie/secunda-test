import httpx

from test_a.domain.entities import Payment


class WebhookError(Exception):
    pass


class HttpWebhookSender:
    def __init__(self, timeout: float) -> None:
        self._timeout = timeout

    async def send(self, payment: Payment) -> None:
        payload = {
            "payment_id": str(payment.id),
            "status": payment.status.value,
            "amount": str(payment.amount),
            "currency": payment.currency.value,
            "created_at": payment.created_at.isoformat() if payment.created_at else None,
            "processed_at": payment.processed_at.isoformat() if payment.processed_at else None,
        }
        async with httpx.AsyncClient() as client:
            response = await client.post(payment.webhook_url, json=payload, timeout=self._timeout)
        if response.is_error:
            raise WebhookError(f"webhook returned {response.status_code}: {response.text[:200]}")
