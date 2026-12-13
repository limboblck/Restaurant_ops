import uuid
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Header, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import (
    AuditLog,
    Branch,
    CashReconciliation,
    CashShift,
    CashTransaction,
    User,
)


class CashShiftOpen(BaseModel):
    branch_id: uuid.UUID
    opening_cash: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    opening_note: str | None = Field(default=None, max_length=500)


class CashShiftClose(BaseModel):
    counted_cash: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    closing_note: str | None = Field(default=None, max_length=500)


class CashTransactionCreate(BaseModel):
    transaction_type: str = Field(pattern="^(cash_in|cash_out|adjustment)$")
    direction: str = Field(pattern="^(in|out)$")
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    reason: str | None = Field(default=None, max_length=500)


router = APIRouter(prefix="/api/cash", tags=["Cash Management"])


def _ensure_branch(db: Session, user: User, branch_id: uuid.UUID, *, lock: bool = False) -> Branch:
    query = select(Branch).where(
        Branch.id == branch_id,
        Branch.restaurant_id == user.restaurant_id,
        Branch.is_active.is_(True),
    )
    allowed = {item.branch_id for item in user.user_branches}
    if allowed:
        query = query.where(Branch.id.in_(allowed))
    if lock:
        query = query.with_for_update()
    branch = db.scalar(query)
    if branch is None:
        raise HTTPException(status_code=404, detail="Branch not found")
    return branch


def _audit(db: Session, user: User, action: str, entity_id: uuid.UUID, details: dict) -> None:
    db.add(
        AuditLog(
            restaurant_id=user.restaurant_id,
            actor_id=user.id,
            action=action,
            entity_type="cash",
            entity_id=entity_id,
            details=details,
        )
    )


@router.post("/shifts/open")
def open_cash_shift(
    payload: CashShiftOpen,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("payments.manage")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    branch = _ensure_branch(db, current_user, payload.branch_id, lock=True)
    existing = db.scalar(
        select(CashShift)
        .where(CashShift.branch_id == branch.id, CashShift.status == "open")
        .with_for_update()
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="An open cash shift already exists")

    count = db.scalar(
        select(func.count(CashShift.id)).where(CashShift.branch_id == branch.id)
    ) or 0
    shift = CashShift(
        restaurant_id=current_user.restaurant_id,
        branch_id=branch.id,
        shift_number=f"CS-{branch.code}-{datetime.now(timezone.utc):%Y%m%d}-{int(count) + 1:04d}",
        status="open",
        opening_cash=payload.opening_cash,
        opening_note=payload.opening_note,
        opened_by=current_user.id,
    )
    db.add(shift)
    db.flush()
    dedupe_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else f"shift-open:{shift.id}"
    db.add(
        CashTransaction(
            restaurant_id=current_user.restaurant_id,
            branch_id=branch.id,
            shift_id=shift.id,
            transaction_type="opening",
            direction="in",
            amount=payload.opening_cash,
            dedupe_key=dedupe_key,
            reference_type="cash_shift",
            reference_id=shift.id,
            reason="Opening cash",
            created_by=current_user.id,
        )
    )
    _audit(
        db,
        current_user,
        "cash.shift.opened",
        shift.id,
        {"branch_id": str(branch.id), "opening_cash": str(payload.opening_cash)},
    )
    db.commit()
    db.refresh(shift)
    return shift


@router.post("/shifts/{shift_id}/transaction")
def add_cash_transaction(
    shift_id: uuid.UUID,
    payload: CashTransactionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("payments.manage")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    shift = db.scalar(
        select(CashShift)
        .where(CashShift.id == shift_id, CashShift.restaurant_id == current_user.restaurant_id)
        .with_for_update()
    )
    if shift is None:
        raise HTTPException(status_code=404, detail="Cash shift not found")
    _ensure_branch(db, current_user, shift.branch_id)
    if shift.status != "open":
        raise HTTPException(status_code=409, detail="Cash shift is closed")

    dedupe_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
    if dedupe_key:
        existing = db.scalar(
            select(CashTransaction).where(
                CashTransaction.shift_id == shift.id,
                CashTransaction.dedupe_key == dedupe_key,
            )
        )
        if existing is not None:
            return existing

    transaction = CashTransaction(
        restaurant_id=current_user.restaurant_id,
        branch_id=shift.branch_id,
        shift_id=shift.id,
        transaction_type=payload.transaction_type,
        direction=payload.direction,
        amount=payload.amount,
        dedupe_key=dedupe_key,
        reason=payload.reason,
        created_by=current_user.id,
    )
    db.add(transaction)
    db.flush()
    _audit(
        db,
        current_user,
        "cash.transaction.recorded",
        transaction.id,
        {
            "shift_id": str(shift.id),
            "transaction_type": payload.transaction_type,
            "direction": payload.direction,
            "amount": str(payload.amount),
        },
    )
    db.commit()
    db.refresh(transaction)
    return transaction


@router.post("/shifts/{shift_id}/close")
def close_cash_shift(
    shift_id: uuid.UUID,
    payload: CashShiftClose,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("payments.manage")),
):
    shift = db.scalar(
        select(CashShift)
        .where(CashShift.id == shift_id, CashShift.restaurant_id == current_user.restaurant_id)
        .with_for_update()
    )
    if shift is None:
        raise HTTPException(status_code=404, detail="Cash shift not found")
    _ensure_branch(db, current_user, shift.branch_id)
    if shift.status != "open":
        raise HTTPException(status_code=409, detail="Cash shift is already closed")

    transactions = db.scalars(
        select(CashTransaction)
        .where(CashTransaction.shift_id == shift.id)
        .with_for_update()
    ).all()
    expected = Decimal("0")
    for transaction in transactions:
        amount = Decimal(str(transaction.amount))
        expected += amount if transaction.direction == "in" else -amount

    counted = Decimal(str(payload.counted_cash))
    variance = counted - expected
    reconciliation = CashReconciliation(
        restaurant_id=current_user.restaurant_id,
        branch_id=shift.branch_id,
        shift_id=shift.id,
        expected_cash=expected,
        counted_cash=counted,
        variance_cash=variance,
        note=payload.closing_note,
        reconciled_by=current_user.id,
    )
    db.add(reconciliation)
    shift.status = "closed"
    shift.closed_at = datetime.now(timezone.utc)
    shift.closed_by = current_user.id
    shift.closing_cash = counted
    shift.expected_cash = expected
    shift.counted_cash = counted
    shift.variance_cash = variance
    shift.closing_note = payload.closing_note
    _audit(
        db,
        current_user,
        "cash.shift.closed",
        shift.id,
        {"expected_cash": str(expected), "counted_cash": str(counted), "variance": str(variance)},
    )
    db.commit()
    db.refresh(shift)
    db.refresh(reconciliation)
    return {"shift": shift, "reconciliation": reconciliation}
