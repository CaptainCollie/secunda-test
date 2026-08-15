from uuid import UUID

import httpx
from sqlalchemy import select

import test_a.infrastructure.persistence.session as session_module
from test_a.domain.exceptions import IdempotencyConflictError
from test_a.infrastructure.api.app import create_app
from test_a.infrastructure.api.routes import get_create_payment_use_case
from test_a.infrastructure.persistence.models import Outbox

API_KEY = "test-key"
WEBHOOK_URL = "http://127.0.0.1:8001/hook"


def _headers(idempotency_key: str, api_key: str = API_KEY) -> dict[str, str]:
    return {"X-API-Key": api_key, "Idempotency-Key": idempotency_key}


def _payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "amount": "100.00",
        "currency": "RUB",
        "description": "Order #1",
        "metadata": {"customer_id": 42},
        "webhook_url": WEBHOOK_URL,
    }
    payload.update(overrides)
    return payload


async def test_requires_api_key(client: httpx.AsyncClient) -> None:
    body = _payload()
    missing = await client.post("/api/v1/payments", json=body)
    assert missing.status_code == 401
    wrong = await client.post(
        "/api/v1/payments",
        json=body,
        headers=_headers("idem-1", api_key="wrong-key"),
    )
    assert wrong.status_code == 401


async def test_create_returns_202(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/payments",
        json=_payload(),
        headers=_headers("idem-create"),
    )
    assert response.status_code == 202
    data = response.json()
    assert UUID(data["payment_id"])
    assert data["status"] == "pending"
    assert data["created_at"]


async def test_duplicate_idempotency_key_returns_same_payment(
    client: httpx.AsyncClient,
) -> None:
    headers = _headers("idem-dup")
    first = await client.post("/api/v1/payments", json=_payload(), headers=headers)
    second = await client.post("/api/v1/payments", json=_payload(), headers=headers)
    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["payment_id"] == second.json()["payment_id"]


async def test_invalid_body_returns_422(client: httpx.AsyncClient) -> None:
    zero_amount = await client.post(
        "/api/v1/payments",
        json=_payload(amount="0.00"),
        headers=_headers("idem-zero"),
    )
    assert zero_amount.status_code == 422
    missing_fields = await client.post(
        "/api/v1/payments",
        json={"amount": "10.00"},
        headers=_headers("idem-missing"),
    )
    assert missing_fields.status_code == 422


async def test_missing_idempotency_key_returns_422(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/payments",
        json=_payload(),
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 422


async def test_get_payment_returns_full_info(client: httpx.AsyncClient) -> None:
    created = (
        await client.post(
            "/api/v1/payments",
            json=_payload(),
            headers=_headers("idem-get"),
        )
    ).json()
    response = await client.get(
        f"/api/v1/payments/{created['payment_id']}",
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == created["payment_id"]
    assert data["status"] == "pending"
    assert data["amount"] == "100.00"
    assert data["currency"] == "RUB"
    assert data["description"] == "Order #1"
    assert data["metadata"] == {"customer_id": 42}
    assert data["webhook_url"] == WEBHOOK_URL
    assert data["idempotency_key"] == "idem-get"


async def test_outbox_aggregate_id_matches_payment_id(
    client: httpx.AsyncClient,
) -> None:
    created = (
        await client.post(
            "/api/v1/payments",
            json=_payload(),
            headers=_headers("idem-outbox"),
        )
    ).json()
    payment_id = created["payment_id"]
    async with session_module.async_session_factory() as session:
        row = await session.execute(select(Outbox).order_by(Outbox.id.desc()).limit(1))
        outbox = row.scalar_one()
    assert str(outbox.aggregate_id) == payment_id


async def test_create_payment_conflict_returns_409() -> None:
    class ConflictUseCase:
        async def create(self, **kwargs: object) -> None:
            raise IdempotencyConflictError()

    app = create_app()
    app.dependency_overrides[get_create_payment_use_case] = lambda: ConflictUseCase()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as test_client:
        response = await test_client.post(
            "/api/v1/payments",
            json=_payload(),
            headers=_headers("idem-conflict"),
        )

    assert response.status_code == 409
    assert response.json() == {"detail": "Idempotency conflict"}


async def test_get_missing_payment_returns_404(client: httpx.AsyncClient) -> None:
    response = await client.get(
        f"/api/v1/payments/{UUID(int=0)}",
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 404
