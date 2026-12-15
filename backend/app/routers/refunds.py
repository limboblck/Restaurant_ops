"""Refund endpoints. Refunds here record manually executed refunds; they do not transfer funds."""
import hashlib
import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import (
    AuditLog, Branch, CashShift, CashTransaction, IdempotencyRecord,
    OrderItem, OrderPayment, Refund, RefundItem, RestaurantOrder, User,
)

CENT = Decimal("0.01")
router = APIRouter(prefix="/api/refunds", tags=["Refunds"])


class RefundItemCreate(BaseModel):
    order_item_id: uuid.UUID | None = None
    quantity: int = Field(default=0, ge=0)
    amount: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class RefundCreate(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    reason: str = Field(min_length=1, max_length=500)
    reference_no: str | None = Field(default=None, max_length=100)
    items: list[RefundItemCreate] = Field(default_factory=list)

    @field_validator("reason")
    @classmethod
    def nonblank_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Refund reason cannot be blank")
        return value


def _money(value: Decimal | int | str) -> Decimal:
    return Decimal(str(value)).quantize(CENT)


def _audit(db: Session, user: User, action: str, entity_id: uuid.UUID, details: dict) -> None:
    db.add(AuditLog(
        restaurant_id=user.restaurant_id,
        actor_id=user.id,
        action=action,
        entity_type="refund",
        entity_id=entity_id,
        details=details,
    ))


@router.post("/orders/{order_id}")
def refund_order(
    order_id: uuid.UUID,
    payload: RefundCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("payments.manage")),
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    clean_key = idempotency_key.strip()
    if not clean_key or len(clean_key) > 150:
        raise HTTPException(status_code=400, detail="Idempotency-Key must contain 1 to 150 characters")

    request_hash = hashlib.sha256(json.dumps(
        {"order_id": str(order_id), **payload.model_dump(mode="json")},
        sort_keys=True, default=str,
    ).encode("utf-8")).hexdigest()

    # Lock the order before checking previous refunds to serialize requests for one order.
    order = db.scalar(
        select(RestaurantOrder).where(
            RestaurantOrder.id == order_id,
            RestaurantOrder.branch_id.in_(
                select(Branch.id).where(Branch.restaurant_id == current_user.restaurant_id)
            ),
        ).with_for_update()
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    allowed_ids = {entry.branch_id for entry in current_user.user_branches}
    if allowed_ids and order.branch_id not in allowed_ids:
        raise HTTPException(status_code=403, detail="No branch access")

    existing = db.scalar(select(Refund).where(
        Refund.restaurant_id == current_user.restaurant_id,
        Refund.operation_key == clean_key,
    ))
    if existing is not None:
        record = db.scalar(select(IdempotencyRecord).where(
            IdempotencyRecord.scope == "refund",
            IdempotencyRecord.operation_key == clean_key,
        ))
        if record is None or record.request_hash != request_hash or existing.order_id != order.id:
            raise HTTPException(status_code=409, detail="Idempotency key reused or cannot be verified")
        return existing

    # This API associates one refund with one payment. Refuse ambiguous multi-payment
    # orders instead of silently allocating the refund to the wrong payment.
    payments = db.scalars(select(OrderPayment).where(
        OrderPayment.order_id == order.id,
    ).order_by(OrderPayment.paid_at.desc()).with_for_update()).all()
    if not payments:
        raise HTTPException(status_code=409, detail="Order has no payment")
    if len(payments) != 1:
        raise HTTPException(status_code=409, detail="Multi-payment refunds require payment allocation")
    payment = payments[0]

    if order.payment_status not in ("paid", "partially_refunded"):
        raise HTTPException(status_code=409, detail="Order is not in a refundable payment state")

    net_paid = _money(payment.amount_received) - _money(payment.change_amount)
    if net_paid <= 0 or net_paid > _money(payment.amount_received):
        raise HTTPException(status_code=409, detail="Payment amounts are inconsistent")
    # A pending refund may later settle. Block further refunds until it is resolved.
    pending = db.scalar(select(func.count(Refund.id)).where(
        Refund.order_id == order.id, Refund.status == "pending",
    ))
    if pending:
        raise HTTPException(status_code=409, detail="Pending refund must be resolved first")

    refunded = _money(db.scalar(select(func.coalesce(func.sum(Refund.amount), 0)).where(
        Refund.order_id == order.id, Refund.status == "completed",
    )) or 0)
    remaining = net_paid - refunded
    amount = _money(payload.amount)
    if remaining <= 0 or amount > remaining:
        raise HTTPException(status_code=422, detail="Refund amount exceeds remaining net paid amount")

    if payload.items:
        if _money(sum((item.amount for item in payload.items), Decimal("0"))) != amount:
            raise HTTPException(status_code=422, detail="Refund item amounts must equal refund amount")
        for item in payload.items:
            if item.order_item_id is not None:
                order_item = db.get(OrderItem, item.order_item_id)
                if order_item is None or order_item.order_id != order.id:
                    raise HTTPException(status_code=404, detail="Refund order item not found")

    refund = Refund(
        restaurant_id=current_user.restaurant_id,
        branch_id=order.branch_id,
        order_id=order.id,
        payment_id=payment.id,
        operation_key=clean_key,
        amount=amount,
        reason=payload.reason,
        status="completed",
        reference_no=payload.reference_no,
        refunded_by=current_user.id,
        refunded_at=datetime.now(timezone.utc),
    )
    db.add(refund)
    db.flush()
    for item in payload.items:
        db.add(RefundItem(
            refund_id=refund.id,
            order_item_id=item.order_item_id,
            quantity=item.quantity,
            amount=item.amount,
        ))

    order.payment_status = "refunded" if amount == remaining else "partially_refunded"
    order.updated_by = current_user.id

    if payment.payment_method == "CASH":
        open_shift = db.scalar(select(CashShift).where(
            CashShift.branch_id == order.branch_id,
            CashShift.status == "open",
        ).with_for_update())
        if open_shift is not None:
            db.add(CashTransaction(
                restaurant_id=current_user.restaurant_id,
                branch_id=order.branch_id,
                shift_id=open_shift.id,
                transaction_type="refund",
                direction="out",
                amount=amount,
                dedupe_key=f"refund:{refund.id}",
                reference_type="refund",
                reference_id=refund.id,
                reason=payload.reason,
                created_by=current_user.id,
            ))

    db.add(IdempotencyRecord(
        scope="refund",
        operation_key=clean_key,
        request_hash=request_hash,
        result_entity_type="refund",
        result_entity_id=refund.id,
        response_snapshot={
            "refund_id": str(refund.id),
            "order_id": str(order.id),
            "amount": str(amount),
        },
    ))
    _audit(db, current_user, "payments.refunded", refund.id, {
        "order_id": str(order.id),
        "payment_id": str(payment.id),
        "amount": str(amount),
        "payment_status": order.payment_status,
        "reason": payload.reason,
    })
    db.commit()
    db.refresh(refund)
    return refund
