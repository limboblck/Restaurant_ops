import hashlib
import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import (
    AuditLog,
    Branch,
    DiningTable,
    DiningTableSession,
    DiningTableSessionHistory,
    DiningTableStatusHistory,
    IdempotencyRecord,
    OrderBill,
    OrderBillItem,
    OrderItem,
    OrderPayment,
    OrderStatusHistory,
    PaymentAttempt,
    PrinterJob,
    PrinterRoute,
    RestaurantOrder,
    User,
)
from app.services.core_stock import deduct_completed_order_stock
from app.schemas import BillMergeCreate, BillSplitCreate
from app.services.order_calculator import money


class PaymentIntentCreate(BaseModel):
    payment_method: str = Field(pattern="^(CARD|QR_TRANSFER)$")
    amount_due: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    reference_no: str | None = Field(default=None, max_length=100)


class PaymentIntentConfirm(BaseModel):
    # Manual reconciliation only; this is NOT a provider confirmation.
    funds_verified: bool = False
    reference_no: str | None = Field(default=None, max_length=100)
    close_table_session: bool = True


class PrinterRouteCreate(BaseModel):
    branch_id: uuid.UUID
    name: str = Field(min_length=1, max_length=100)
    route_type: str = Field(default="receipt", pattern="^(receipt|kitchen)$")
    transport: str = Field(default="browser", pattern="^(browser|network|usb|disabled)$")
    endpoint: str | None = Field(default=None, max_length=500)
    paper_width_mm: int = Field(default=80, ge=58, le=300)
    settings: dict = Field(default_factory=dict)


router = APIRouter(prefix="/api/pos", tags=["POS Completion"])


def _ensure_order(db: Session, user: User, order_id: uuid.UUID, *, lock: bool = False):
    query = (
        select(RestaurantOrder)
        .join(Branch, RestaurantOrder.branch_id == Branch.id)
        .where(
            RestaurantOrder.id == order_id,
            Branch.restaurant_id == user.restaurant_id,
        )
    )
    allowed = {item.branch_id for item in user.user_branches}
    if allowed:
        query = query.where(RestaurantOrder.branch_id.in_(allowed))
    if lock:
        query = query.with_for_update()
    order = db.scalar(query)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


def _audit(db: Session, user: User, action: str, entity_type: str, entity_id: uuid.UUID, details: dict) -> None:
    db.add(
        AuditLog(
            restaurant_id=user.restaurant_id,
            actor_id=user.id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
        )
    )


@router.get("/orders/{order_id}/bills")
def list_order_bills(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    order = _ensure_order(db, current_user, order_id)
    bills = db.scalars(
        select(OrderBill)
        .where(OrderBill.order_id == order.id)
        .order_by(OrderBill.created_at)
    ).all()
    result = []
    for bill in bills:
        items = db.scalars(
            select(OrderBillItem).where(OrderBillItem.bill_id == bill.id)
        ).all()
        result.append(
            {
                "id": bill.id,
                "bill_number": bill.bill_number,
                "status": bill.status,
                "subtotal": bill.subtotal,
                "total": bill.total,
                "items": [
                    {"id": item.id, "order_item_id": item.order_item_id, "quantity": item.quantity, "amount": item.amount}
                    for item in items
                ],
            }
        )
    return result


@router.post("/orders/{order_id}/bills/split")
def split_order_bills(
    order_id: uuid.UUID,
    payload: BillSplitCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
):
    order = _ensure_order(db, current_user, order_id, lock=True)
    if order.status in {"completed", "cancelled"}:
        raise HTTPException(status_code=409, detail="Cannot split a closed order")

    # Validate the entire allocation before writing any bill records.
    items = db.scalars(select(OrderItem).where(
        OrderItem.order_id == order.id, OrderItem.is_active.is_(True)
    ).with_for_update()).all()
    item_by_id = {item.id: item for item in items}
    if not items or len(payload.bills) < 2:
        raise HTTPException(status_code=422, detail="At least two bills and one active item are required")
    allocated: dict[uuid.UUID, int] = {}
    entries = []
    for bill_index, bill_lines in enumerate(payload.bills):
        if not bill_lines:
            raise HTTPException(status_code=422, detail="Each bill must contain an item")
        seen: set[uuid.UUID] = set()
        for line in bill_lines:
            item = item_by_id.get(line.order_item_id)
            if item is None:
                raise HTTPException(status_code=422, detail="Invalid or inactive order item")
            if line.order_item_id in seen:
                raise HTTPException(status_code=422, detail="Duplicate item within one bill")
            seen.add(line.order_item_id)
            if line.quantity <= 0:
                raise HTTPException(status_code=422, detail="Split quantity must be positive")
            allocated[item.id] = allocated.get(item.id, 0) + line.quantity
            entries.append((bill_index, item, line.quantity))
    if any(allocated.get(item.id, 0) != item.quantity for item in items):
        raise HTTPException(status_code=422, detail="Every active item quantity must be allocated exactly once")
    if db.scalars(select(OrderBill).where(OrderBill.order_id == order.id).with_for_update()).first():
        raise HTTPException(status_code=409, detail="Bills already exist")
    if order.payment_status != "unpaid":
        raise HTTPException(status_code=409, detail="Cannot split a paid order")

    # Allocate the exact grand total by net item value, including discounts,
    # taxes, service charges and delivery fees. Largest-remainder rounding
    # guarantees that bill totals sum to the order's stored grand total.
    weights = [
        max(Decimal("0"),
            (Decimal(str(item.line_subtotal)) - Decimal(str(item.item_discount_amount)))
            * Decimal(quantity) / Decimal(item.quantity))
        for _, item, quantity in entries
    ]
    weight_sum = sum(weights, Decimal("0"))
    total_cents = int((money(order.grand_total) * 100).to_integral_value())
    if weight_sum == 0 and total_cents > 0:
        raise HTTPException(status_code=422, detail="Cannot allocate charges without positive item value")
    raw = [(Decimal(total_cents) * w / weight_sum) if weight_sum else Decimal(0) for w in weights]
    cents = [int(x) for x in raw]
    remaining_cents = total_cents - sum(cents)
    for index in sorted(range(len(raw)), key=lambda i: (-(raw[i] - cents[i]), i))[:remaining_cents]:
        cents[index] += 1

    # Item amounts carry their allocated payable share, not raw subtotal.
    # The separate bill.subtotal field retains the pre-adjustment subtotal.
    bills = []
    for index in range(len(payload.bills)):
        bill = OrderBill(
            restaurant_id=current_user.restaurant_id,
            branch_id=order.branch_id,
            order_id=order.id,
            bill_number=f"{order.order_number}-B{index + 1}",
            status="open",
            created_by=current_user.id,
        )
        db.add(bill)
        db.flush()
        bills.append(bill)
    for i, (bill_index, item, quantity) in enumerate(entries):
        bill = bills[bill_index]
        raw_subtotal = Decimal(str(item.line_subtotal)) * Decimal(quantity) / Decimal(item.quantity)
        bill.subtotal = money(Decimal(str(bill.subtotal)) + raw_subtotal)
        amount = Decimal(cents[i]) / Decimal(100)
        bill.total = money(Decimal(str(bill.total)) + amount)
        db.add(OrderBillItem(
            bill_id=bill.id,
            order_item_id=item.id,
            quantity=quantity,
            amount=amount,
        ))
    created = bills
    if sum((Decimal(str(bill.total)) for bill in bills), Decimal(0)) != money(order.grand_total):
        raise HTTPException(status_code=500, detail="Bill allocation reconciliation failed")

    _audit(
        db,
        current_user,
        "pos.bills.split",
        "order",
        order.id,
        {"bill_count": len(created), "bill_ids": [str(bill.id) for bill in created]},
    )
    db.commit()
    return {"order_id": order.id, "bills": [{"id": bill.id, "bill_number": bill.bill_number, "total": bill.total} for bill in created]}


@router.post("/orders/{order_id}/bills/merge")
def merge_order_bills(
    order_id: uuid.UUID,
    payload: BillMergeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
):
    order = _ensure_order(db, current_user, order_id, lock=True)
    bill_ids = set(payload.source_bill_ids)
    if payload.target_bill_id in bill_ids:
        raise HTTPException(status_code=422, detail="Target bill cannot be in source bills")
    bills = db.scalars(
        select(OrderBill)
        .where(OrderBill.order_id == order.id, OrderBill.id.in_(bill_ids | {payload.target_bill_id}))
        .with_for_update()
    ).unique().all()
    by_id = {bill.id: bill for bill in bills}
    target = by_id.get(payload.target_bill_id)
    if target is None or target.status != "open":
        raise HTTPException(status_code=404, detail="Open target bill not found")
    if len(bills) != len(bill_ids) + 1:
        raise HTTPException(status_code=404, detail="One or more bills not found")

    for source_id in bill_ids:
        source = by_id[source_id]
        if source.status != "open":
            raise HTTPException(status_code=409, detail="Only open bills can be merged")
        source_items = db.scalars(select(OrderBillItem).where(OrderBillItem.bill_id == source.id).with_for_update()).all()
        for source_item in source_items:
            existing = db.scalar(
                select(OrderBillItem).where(
                    OrderBillItem.bill_id == target.id,
                    OrderBillItem.order_item_id == source_item.order_item_id,
                )
            )
            if existing is not None:
                existing.quantity += source_item.quantity
                existing.amount = money(Decimal(str(existing.amount)) + Decimal(str(source_item.amount)))
                db.delete(source_item)
            else:
                source_item.bill_id = target.id
        target.subtotal = money(Decimal(str(target.subtotal)) + Decimal(str(source.subtotal)))
        target.total = money(Decimal(str(target.total)) + Decimal(str(source.total)))
        source.status = "cancelled"

    _audit(
        db,
        current_user,
        "pos.bills.merged",
        "order",
        order.id,
        {"target_bill_id": str(target.id), "source_bill_ids": [str(item) for item in bill_ids]},
    )
    db.commit()
    db.refresh(target)
    return {"id": target.id, "bill_number": target.bill_number, "subtotal": target.subtotal, "total": target.total}


@router.post("/orders/{order_id}/payment-intents")
def create_payment_intent(
    order_id: uuid.UUID,
    payload: PaymentIntentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    order = _ensure_order(db, current_user, order_id, lock=True)
    if order.payment_status == "paid":
        raise HTTPException(status_code=409, detail="Order is already paid")
    due = money(order.grand_total)
    if money(payload.amount_due) != due:
        raise HTTPException(status_code=422, detail="Payment intent amount must equal the order total")

    operation_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else str(uuid.uuid4())
    existing = db.scalar(
        select(PaymentAttempt)
        .where(PaymentAttempt.restaurant_id == current_user.restaurant_id, PaymentAttempt.operation_key == operation_key)
        .with_for_update()
    )
    request_hash = hashlib.sha256(
        json.dumps(
            {"order_id": str(order_id), "payment_method": payload.payment_method, "amount_due": str(due), "reference_no": payload.reference_no},
            sort_keys=True,
        ).encode()
    ).hexdigest()
    if existing is not None:
        if existing.request_hash != request_hash:
            raise HTTPException(status_code=409, detail="Idempotency key reused with different payment intent")
        return {"id": existing.id, "status": existing.status, "payment_method": existing.payment_method}

    attempt = PaymentAttempt(
        restaurant_id=current_user.restaurant_id,
        branch_id=order.branch_id,
        order_id=order.id,
        operation_key=operation_key,
        request_hash=request_hash,
        payment_method=payload.payment_method,
        amount_due=due,
        amount_received=due,
        reference_no=payload.reference_no,
        status="processing",
        created_by=current_user.id,
    )
    db.add(attempt)
    db.flush()
    _audit(
        db,
        current_user,
        "payments.intent_created",
        "payment_attempt",
        attempt.id,
        {"order_id": str(order.id), "payment_method": payload.payment_method, "amount_due": str(due)},
    )
    db.commit()
    db.refresh(attempt)
    return {"id": attempt.id, "status": attempt.status, "payment_method": attempt.payment_method}


@router.post("/orders/{order_id}/payment-intents/{attempt_id}/confirm")
def confirm_payment_intent(
    order_id: uuid.UUID,
    attempt_id: uuid.UUID,
    payload: PaymentIntentConfirm,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("payments.manage")),
):
    order = _ensure_order(db, current_user, order_id, lock=True)
    attempt = db.scalar(
        select(PaymentAttempt)
        .where(PaymentAttempt.id == attempt_id, PaymentAttempt.order_id == order.id)
        .with_for_update()
    )
    if attempt is None:
        raise HTTPException(status_code=404, detail="Payment attempt not found")
    if attempt.status == "completed":
        existing = db.get(OrderPayment, attempt.result_payment_id)
        if existing is None:
            raise HTTPException(status_code=409, detail="Confirmed payment result unavailable")
        return {
            "id": existing.id,
            "order_id": existing.order_id,
            "order_number": order.order_number,
            "payment_method": existing.payment_method,
            "amount_due": existing.amount_due,
            "amount_received": existing.amount_received,
            "change_amount": existing.change_amount,
            "reference_no": existing.reference_no,
            "paid_at": existing.paid_at,
        }
    if attempt.status != "processing":
        raise HTTPException(status_code=409, detail="Payment attempt cannot be confirmed")
    if order.payment_status != "unpaid":
        raise HTTPException(status_code=409, detail="Order is no longer unpaid")
    if attempt.restaurant_id != current_user.restaurant_id or attempt.branch_id != order.branch_id:
        raise HTTPException(status_code=404, detail="Payment attempt not found")
    if money(attempt.amount_due) != money(order.grand_total):
        raise HTTPException(status_code=409, detail="Payment amount differs from current order total")
    if attempt.payment_method not in {"CARD", "QR_TRANSFER"}:
        raise HTTPException(status_code=409, detail="Unsupported payment method")
    # Fail closed: the existing frontend must be updated to obtain a deliberate
    # manual confirmation after checking a bank/terminal settlement record.
    if payload.funds_verified is not True:
        raise HTTPException(status_code=409, detail="Verify funds with bank/terminal before manual confirmation")
    confirmed_reference = (payload.reference_no or attempt.reference_no or "").strip()
    if not confirmed_reference:
        raise HTTPException(status_code=422, detail="A verified transaction reference is required")
    attempt.reference_no = confirmed_reference
    payment = OrderPayment(
        order_id=order.id,
        payment_method=attempt.payment_method,
        amount_due=attempt.amount_due,
        amount_received=attempt.amount_received,
        change_amount=Decimal("0"),
        reference_no=attempt.reference_no,
        paid_by=current_user.id,
        paid_at=datetime.now(timezone.utc),
    )
    db.add(payment)
    db.flush()
    attempt.status = "completed"
    attempt.result_payment_id = payment.id
    attempt.updated_at = datetime.now(timezone.utc)
    order.payment_status = "paid"
    order.is_held = False
    order.updated_by = current_user.id
    if order.status != "completed":
        previous_status = order.status
        order.status = "completed"
        db.add(
            OrderStatusHistory(
                order_id=order.id,
                from_status=previous_status,
                to_status="completed",
                reason="Card or manual QR payment confirmed",
                changed_by=current_user.id,
            )
        )
    deduct_completed_order_stock(db, order, current_user)
    if (
        payload.close_table_session
        and order.order_type == "dine_in"
        and order.table_session_id is not None
    ):
        table_session = db.scalar(
            select(DiningTableSession)
            .where(DiningTableSession.id == order.table_session_id, DiningTableSession.closed_at.is_(None))
            .with_for_update()
        )
        if table_session is not None:
            table_session.closed_at = datetime.now(timezone.utc)
            table_session.closed_by = current_user.id
            table = db.scalar(
                select(DiningTable)
                .where(DiningTable.id == table_session.table_id)
                .with_for_update()
            )
            if table is not None:
                previous_status = table.status
                table.status = "cleaning"
                db.add(
                    DiningTableStatusHistory(
                        table_id=table.id,
                        session_id=table_session.id,
                        from_status=previous_status,
                        to_status="cleaning",
                        reason="Closed after confirmed POS payment",
                        changed_by=current_user.id,
                    )
                )
            db.add(
                DiningTableSessionHistory(
                    session_id=table_session.id,
                    action="closed",
                    from_table_id=table_session.table_id,
                    actor_id=current_user.id,
                    details={"order_id": str(order.id), "payment_method": payment.payment_method},
                )
            )
    _audit(
        db,
        current_user,
        "payments.confirmed",
        "payment",
        payment.id,
        {"order_id": str(order.id), "payment_method": payment.payment_method, "reference_no": payment.reference_no, "verification_mode": "manual", "verified_by": str(current_user.id)},
    )
    db.commit()
    db.refresh(payment)
    return {
        "id": payment.id,
        "order_id": payment.order_id,
        "order_number": order.order_number,
        "payment_method": payment.payment_method,
        "amount_due": payment.amount_due,
        "amount_received": payment.amount_received,
        "change_amount": payment.change_amount,
        "reference_no": payment.reference_no,
        "paid_at": payment.paid_at,
    }


@router.post("/printer-routes")
def create_printer_route(
    payload: PrinterRouteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("settings.manage")),
):
    branch = db.scalar(
        select(Branch).where(
            Branch.id == payload.branch_id,
            Branch.restaurant_id == current_user.restaurant_id,
            Branch.is_active.is_(True),
        )
    )
    if branch is None:
        raise HTTPException(status_code=404, detail="Branch not found")
    allowed = {item.branch_id for item in current_user.user_branches}
    if allowed and branch.id not in allowed:
        raise HTTPException(status_code=403, detail="No branch access")
    duplicate = db.scalar(
        select(PrinterRoute).where(PrinterRoute.branch_id == branch.id, PrinterRoute.name == payload.name)
    )
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="Printer route already exists")
    route = PrinterRoute(
        restaurant_id=current_user.restaurant_id,
        branch_id=branch.id,
        name=payload.name,
        route_type=payload.route_type,
        transport=payload.transport,
        endpoint=payload.endpoint,
        paper_width_mm=payload.paper_width_mm,
        settings=payload.settings,
        created_by=current_user.id,
    )
    db.add(route)
    db.flush()
    _audit(
        db,
        current_user,
        "pos.printer_route.created",
        "printer_route",
        route.id,
        {"branch_id": str(branch.id), "route_type": route.route_type, "transport": route.transport},
    )
    db.commit()
    db.refresh(route)
    return route


@router.get("/printer-routes")
def list_printer_routes(
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    allowed = {item.branch_id for item in current_user.user_branches}
    if allowed and branch_id not in allowed:
        raise HTTPException(status_code=403, detail="No branch access")
    return db.scalars(
        select(PrinterRoute)
        .where(PrinterRoute.branch_id == branch_id, PrinterRoute.restaurant_id == current_user.restaurant_id)
        .order_by(PrinterRoute.name)
    ).all()


@router.post("/orders/{order_id}/receipts")
def generate_receipt_payload(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    order = _ensure_order(db, current_user, order_id)
    payment = db.scalar(
        select(OrderPayment)
        .where(OrderPayment.order_id == order.id)
        .order_by(OrderPayment.paid_at.desc())
    )
    if payment is None:
        raise HTTPException(status_code=409, detail="Order has no payment")

    payload = {
        "format": "80mm-json",
        "restaurant_id": str(current_user.restaurant_id),
        "branch_id": str(order.branch_id),
        "order_id": str(order.id),
        "order_number": order.order_number,
        "order_type": order.order_type,
        "currency": order.currency,
        "subtotal": str(order.subtotal),
        "order_discount": str(order.order_discount),
        "service_charge": str(order.service_charge),
        "tax_amount": str(order.tax_amount),
        "delivery_fee": str(order.delivery_fee),
        "grand_total": str(order.grand_total),
        "payment": {
            "id": str(payment.id),
            "method": payment.payment_method,
            "amount_due": str(payment.amount_due),
            "amount_received": str(payment.amount_received),
            "change_amount": str(payment.change_amount),
            "reference_no": payment.reference_no,
            "paid_at": payment.paid_at.isoformat(),
        },
        "items": [
            {
                "order_item_id": str(item.id),
                "name_lo": item.name_lo_snapshot,
                "name_en": item.name_en_snapshot,
                "quantity": item.quantity,
                "unit_price": str(item.unit_price),
                "line_subtotal": str(item.line_subtotal),
            }
            for item in order.items
            if item.is_active
        ],
    }
    operation_key = f"receipt:{payment.id}"
    existing = db.scalar(
        select(PrinterJob).where(
            PrinterJob.operation_key == operation_key,
            PrinterJob.entity_id == payment.id,
        )
    )
    if existing is not None:
        return existing.payload
    route = db.scalar(
        select(PrinterRoute)
        .where(
            PrinterRoute.branch_id == order.branch_id,
            PrinterRoute.route_type == "receipt",
            PrinterRoute.is_active.is_(True),
        )
        .order_by(PrinterRoute.created_at)
    )
    job = PrinterJob(
        restaurant_id=current_user.restaurant_id,
        branch_id=order.branch_id,
        route_id=route.id if route else None,
        route_type="receipt",
        entity_type="order_payment",
        entity_id=payment.id,
        operation_key=operation_key,
        payload=payload,
        status="queued",
        created_by=current_user.id,
    )
    db.add(job)
    db.flush()
    _audit(
        db,
        current_user,
        "pos.receipt.generated",
        "printer_job",
        job.id,
        {"order_id": str(order.id), "payment_id": str(payment.id)},
    )
    db.commit()
    return payload
