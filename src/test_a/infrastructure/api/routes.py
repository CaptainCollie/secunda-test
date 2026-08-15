from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status

from test_a.application.create_payment import CreatePaymentUseCase
from test_a.application.get_payment import GetPaymentUseCase
from test_a.bootstrap import build_create_payment_use_case, build_get_payment_use_case
from test_a.domain.exceptions import IdempotencyConflictError
from test_a.infrastructure.api.schemas import (
    PaymentCreate,
    PaymentCreatedResponse,
    PaymentResponse,
)
from test_a.infrastructure.api.security import require_api_key

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_api_key)])

_create_payment_use_case = build_create_payment_use_case()
_get_payment_use_case = build_get_payment_use_case()


def get_create_payment_use_case() -> CreatePaymentUseCase:
    return _create_payment_use_case


def get_payment_use_case() -> GetPaymentUseCase:
    return _get_payment_use_case


@router.post(
    "/payments",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=PaymentCreatedResponse,
)
async def create_payment_endpoint(
    payload: PaymentCreate,
    idempotency_key: str = Header(...),
    use_case: CreatePaymentUseCase = Depends(get_create_payment_use_case),
) -> PaymentCreatedResponse:
    try:
        payment = await use_case.create(
            idempotency_key=idempotency_key,
            amount=payload.amount,
            currency=payload.currency,
            description=payload.description,
            metadata=payload.metadata,
            webhook_url=str(payload.webhook_url),
        )
    except IdempotencyConflictError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Idempotency conflict",
        ) from None
    assert payment.created_at is not None
    return PaymentCreatedResponse(
        payment_id=payment.id,
        status=payment.status,
        created_at=payment.created_at,
    )


@router.get("/payments/{payment_id}", response_model=PaymentResponse)
async def get_payment_endpoint(
    payment_id: UUID,
    use_case: GetPaymentUseCase = Depends(get_payment_use_case),
) -> PaymentResponse:
    payment = await use_case.get(payment_id)
    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found",
        )
    return PaymentResponse.model_validate(payment)
