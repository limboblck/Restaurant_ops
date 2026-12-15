import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.dependencies import get_user_permission_codes, require_permission
from app.models import (
    OrderPayment,
    PaymentAttempt,
    CashShift,
    CashTransaction,
    AuditLog,
    Branch,
    DiningTable,
    DiningTableSession,
    DiningTableSessionHistory,
    DiningTableStatusHistory,
    KitchenStation,
    KitchenTicketStatusHistory,
    KitchenItemStatusHistory,
    KitchenTicket,
    KitchenTicketItem,
    MenuCategory,
    MenuCategoryKitchenStation,
    MenuItem,
    MenuItemBranch,
    MenuItemKitchenStation,
    MenuModifierGroup,
    MenuModifierOption,
    OrderAdjustment,
    OrderCancellation,
    OrderEditHistory,
    OrderItem,
    OrderItemModifier,
    OrderStatusHistory,
    RestaurantOrder,
    User,
)
from app.schemas import (
    OrderPaymentCreate,
    OrderPaymentOut,
    PaymentMethod,
    KitchenStationCreate,
    KitchenStationOut,
    KitchenTicketOut,
    MenuItemStationUpdate,
    OrderBranchOut,
    OrderCancelInput,
    OrderContextOut,
    OrderCreate,
    OrderEditHistoryOut,
    OrderHoldUpdate,
    OrderItemInput,
    OrderOut,
    OrderSettingsUpdate,
    OrderStatus,
    OrderStatusUpdate,
    OrderType,
    OrderUpdate,
)
from app.services.order_calculator import (
    OrderLineAmounts,
    calculate_order_totals,
    money,
)
from app.services.table_sessions import open_table_session_record
from app.services.kitchen import (
    notify_order_viewers,
    record_item_status,
    record_kitchen_event,
    record_ticket_status,
    status_after_item_change,
)
from app.services.core_stock import (
    deduct_completed_order_stock,
    release_order_stock_reservations,
    sync_order_stock_reservations,
)

router = APIRouter(prefix="/api/orders", tags=["Orders"])

ALLOWED_STATUS_TRANSITIONS = {
    OrderStatus.DRAFT: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED},
    OrderStatus.CONFIRMED: {OrderStatus.SENT_TO_KITCHEN, OrderStatus.CANCELLED},
    OrderStatus.SENT_TO_KITCHEN: {OrderStatus.PREPARING, OrderStatus.CANCELLED},
    OrderStatus.PREPARING: {OrderStatus.READY, OrderStatus.CANCELLED},
    OrderStatus.READY: {OrderStatus.SERVED, OrderStatus.CANCELLED},
    OrderStatus.SERVED: {OrderStatus.COMPLETED},
    OrderStatus.COMPLETED: set(),
    OrderStatus.CANCELLED: set(),
}
EDITABLE_STATUSES = {
    OrderStatus.DRAFT.value,
    OrderStatus.CONFIRMED.value,
    OrderStatus.SENT_TO_KITCHEN.value,
    OrderStatus.PREPARING.value,
}
CLOSED_STATUSES = {OrderStatus.COMPLETED.value, OrderStatus.CANCELLED.value}
ZERO = Decimal("0")


@dataclass(frozen=True)
class ModifierSnapshot:
    modifier_option_id: uuid.UUID
    group_name_lo: str
    group_name_en: str
    name_lo: str
    name_en: str
    unit_price: Decimal
    quantity: int


@dataclass(frozen=True)
class PreparedOrderLine:
    source: OrderItemInput
    name_lo: str
    name_en: str
    image_url: str | None
    unit_price: Decimal
    line_subtotal: Decimal
    item_discount: Decimal
    modifiers: tuple[ModifierSnapshot, ...]
    existing: OrderItem | None
    unchanged: bool


def audit(
    db: Session,
    user: User,
    action: str,
    entity_id: uuid.UUID,
    details: dict,
) -> None:
    db.add(
        AuditLog(
            restaurant_id=user.restaurant_id,
            actor_id=user.id,
            action=action,
            entity_type="order",
            entity_id=entity_id,
            details=details,
        )
    )


def ensure_branch_access(
    db: Session,
    user: User,
    branch_id: uuid.UUID,
    *,
    require_active: bool = False,
    lock: bool = False,
) -> Branch:
    query = select(Branch).where(
        Branch.id == branch_id,
        Branch.restaurant_id == user.restaurant_id,
    )
    allowed_ids = {assignment.branch_id for assignment in user.user_branches}
    if allowed_ids:
        query = query.where(Branch.id.in_(allowed_ids))
    if lock:
        query = query.with_for_update()
    branch = db.scalar(query)
    if branch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    if require_active and not branch.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Branch is inactive")
    return branch


def order_query(db: Session, user: User, order_id: uuid.UUID, *, lock: bool = False) -> RestaurantOrder:
    query = (
        select(RestaurantOrder)
        .join(Branch, RestaurantOrder.branch_id == Branch.id)
        .options(
            selectinload(RestaurantOrder.items).selectinload(OrderItem.modifiers),
            selectinload(RestaurantOrder.status_history),
            selectinload(RestaurantOrder.adjustments),
        )
        .execution_options(populate_existing=True)
        .where(
            RestaurantOrder.id == order_id,
            Branch.restaurant_id == user.restaurant_id,
        )
    )
    allowed_ids = {assignment.branch_id for assignment in user.user_branches}
    if allowed_ids:
        query = query.where(RestaurantOrder.branch_id.in_(allowed_ids))
    if lock:
        query = query.with_for_update(of=RestaurantOrder)
    order = db.scalar(query)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return order


def get_order_output(db: Session, user: User, order_id: uuid.UUID) -> OrderOut:
    order = db.scalar(
        select(RestaurantOrder)
        .options(
            selectinload(RestaurantOrder.items).selectinload(OrderItem.modifiers),
            selectinload(RestaurantOrder.status_history),
            selectinload(RestaurantOrder.adjustments),
        )
        .execution_options(populate_existing=True)
        .where(
            RestaurantOrder.id == order_id,
            RestaurantOrder.branch_id.in_(
                select(Branch.id).where(Branch.restaurant_id == user.restaurant_id)
            ),
        )
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    allowed_ids = {assignment.branch_id for assignment in user.user_branches}
    if allowed_ids and order.branch_id not in allowed_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return OrderOut.model_validate(order)


def serialize_request(payload: OrderCreate) -> str:
    return json.dumps(
        payload.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def item_modifiers_match(item: OrderItem, input_item: OrderItemInput) -> bool:
    old = sorted(
        ((str(mod.modifier_option_id), mod.quantity) for mod in item.modifiers),
        key=lambda value: value[0],
    )
    new = sorted(
        ((str(mod.modifier_option_id), mod.quantity) for mod in input_item.modifier_options),
        key=lambda value: value[0],
    )
    return old == new


def prepare_order_line(
    db: Session,
    payload: OrderItemInput,
    branch: Branch,
    user: User,
    existing: OrderItem | None = None,
) -> PreparedOrderLine:
    if existing is not None and existing.menu_item_id == payload.menu_item_id and item_modifiers_match(existing, payload):
        modifier_snapshots = tuple(
            ModifierSnapshot(
                modifier_option_id=modifier.modifier_option_id,
                group_name_lo=modifier.group_name_lo_snapshot,
                group_name_en=modifier.group_name_en_snapshot,
                name_lo=modifier.name_lo_snapshot,
                name_en=modifier.name_en_snapshot,
                unit_price=modifier.unit_price,
                quantity=modifier.quantity,
            )
            for modifier in existing.modifiers
            if modifier.modifier_option_id is not None
        )
        modifier_total = sum(
            (entry.unit_price * entry.quantity for entry in modifier_snapshots),
            ZERO,
        )
        line_subtotal = money((existing.unit_price + modifier_total) * payload.quantity)
        return PreparedOrderLine(
            source=payload,
            name_lo=existing.name_lo_snapshot,
            name_en=existing.name_en_snapshot,
            image_url=existing.image_url_snapshot,
            unit_price=existing.unit_price,
            line_subtotal=line_subtotal,
            item_discount=payload.item_discount_amount,
            modifiers=modifier_snapshots,
            existing=existing,
            unchanged=(
                payload.quantity == existing.quantity
                and payload.notes == existing.notes
                and payload.item_discount_amount == existing.item_discount_amount
            ),
        )

    item = db.scalar(
        select(MenuItem)
        .options(
            selectinload(MenuItem.category),
            selectinload(MenuItem.branch_overrides),
            selectinload(MenuItem.modifier_groups).selectinload(MenuModifierGroup.options),
        )
        .where(
            MenuItem.id == payload.menu_item_id,
            MenuItem.restaurant_id == user.restaurant_id,
        )
    )
    if item is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Menu item is not available")
    if not item.category.is_active:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Menu category is inactive")
    branch_override = next(
        (override for override in item.branch_overrides if override.branch_id == branch.id),
        None,
    )
    if not item.is_available or (branch_override is not None and branch_override.is_available is False):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Menu item is unavailable at this branch")

    modifier_groups = {
        group.id: group
        for group in item.modifier_groups
        if group.is_active
    }
    options_by_id = {
        option.id: (group, option)
        for group in modifier_groups.values()
        for option in group.options
        if option.is_available
    }
    selected_by_group: dict[uuid.UUID, list[tuple[MenuModifierGroup, MenuModifierOption, int]]] = {
        group_id: [] for group_id in modifier_groups
    }
    for selected in payload.modifier_options:
        selection = options_by_id.get(selected.modifier_option_id)
        if selection is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="A selected modifier is unavailable",
            )
        group, option = selection
        selected_by_group[group.id].append((group, option, selected.quantity))
    for group_id, group in modifier_groups.items():
        count = len(selected_by_group[group_id])
        if count < group.min_selection or count > group.max_selection:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Select between {group.min_selection} and {group.max_selection} options for {group.name_en}",
            )

    effective_price = (
        branch_override.price_override
        if branch_override is not None and branch_override.price_override is not None
        else item.price
    )
    modifier_snapshots = tuple(
        ModifierSnapshot(
            modifier_option_id=option.id,
            group_name_lo=group.name_lo,
            group_name_en=group.name_en,
            name_lo=option.name_lo,
            name_en=option.name_en,
            unit_price=option.price_delta,
            quantity=modifier_quantity,
        )
        for selections in selected_by_group.values()
        for group, option, modifier_quantity in selections
    )
    modifier_total = sum(
        (entry.unit_price * entry.quantity for entry in modifier_snapshots),
        ZERO,
    )
    line_subtotal = money((effective_price + modifier_total) * payload.quantity)
    if payload.item_discount_amount > line_subtotal:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Item discount cannot exceed the line subtotal",
        )
    return PreparedOrderLine(
        source=payload,
        name_lo=item.name_lo,
        name_en=item.name_en,
        image_url=item.image_url,
        unit_price=effective_price,
        line_subtotal=line_subtotal,
        item_discount=payload.item_discount_amount,
        modifiers=modifier_snapshots,
        existing=existing,
        unchanged=False,
    )


def add_order_status(
    db: Session,
    order: RestaurantOrder,
    user: User,
    next_status: OrderStatus,
    reason: str | None = None,
) -> None:
    previous_status = OrderStatus(order.status)
    if next_status not in ALLOWED_STATUS_TRANSITIONS[previous_status]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot change order status from {previous_status.value} to {next_status.value}",
        )
    order.status = next_status.value
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=previous_status.value,
            to_status=next_status.value,
            reason=reason,
            changed_by=user.id,
        )
    )
    if next_status == OrderStatus.COMPLETED:
        deduct_completed_order_stock(db, order, user)
    elif next_status == OrderStatus.CANCELLED:
        release_order_stock_reservations(db, order, user)
    else:
        sync_order_stock_reservations(db, order, user)


def active_item_snapshot(order: RestaurantOrder) -> list[dict]:
    return [
        {
            "id": str(item.id),
            "menu_item_id": str(item.menu_item_id),
            "name_lo": item.name_lo_snapshot,
            "name_en": item.name_en_snapshot,
            "unit_price": str(item.unit_price),
            "quantity": item.quantity,
            "notes": item.notes,
            "line_subtotal": str(item.line_subtotal),
            "item_discount_amount": str(item.item_discount_amount),
            "is_active": item.is_active,
            "modifiers": [
                {
                    "modifier_option_id": str(modifier.modifier_option_id) if modifier.modifier_option_id else None,
                    "name_en": modifier.name_en_snapshot,
                    "unit_price": str(modifier.unit_price),
                    "quantity": modifier.quantity,
                }
                for modifier in item.modifiers
            ],
        }
        for item in order.items
    ]


def order_snapshot(order: RestaurantOrder) -> dict:
    return {
        "revision_number": order.revision_number,
        "status": order.status,
        "is_held": order.is_held,
        "order_type": order.order_type,
        "customer_name": order.customer_name,
        "customer_phone": order.customer_phone,
        "pickup_notes": order.pickup_notes,
        "delivery_address": order.delivery_address,
        "delivery_instructions": order.delivery_instructions,
        "subtotal": str(order.subtotal),
        "item_discount_total": str(order.item_discount_total),
        "order_discount": str(order.order_discount),
        "service_charge": str(order.service_charge),
        "tax_amount": str(order.tax_amount),
        "delivery_fee": str(order.delivery_fee),
        "grand_total": str(order.grand_total),
        "items": active_item_snapshot(order),
    }


def apply_order_totals(
    db: Session,
    order: RestaurantOrder,
    lines: list[OrderItem],
    *,
    order_discount: Decimal,
    delivery_fee: Decimal,
    revision_number: int,
) -> None:
    totals = calculate_order_totals(
        [
            OrderLineAmounts(item.line_subtotal, item.item_discount_amount)
            for item in lines
        ],
        order_discount=order_discount,
        service_charge_rate=order.service_charge_rate,
        tax_rate=order.tax_rate,
        delivery_fee=delivery_fee,
    )
    order.subtotal = totals.subtotal
    order.item_discount_total = totals.item_discount_total
    order.order_discount = totals.order_discount
    order.service_charge_rate = totals.service_charge_rate
    order.service_charge = totals.service_charge
    order.tax_rate = totals.tax_rate
    order.tax_amount = totals.tax_amount
    order.delivery_fee = totals.delivery_fee
    order.grand_total = totals.grand_total

    db.query(OrderAdjustment).filter(
        OrderAdjustment.order_id == order.id,
        OrderAdjustment.is_current.is_(True),
    ).update({"is_current": False}, synchronize_session=False)
    adjustments = []
    for item in lines:
        if item.item_discount_amount > ZERO:
            adjustments.append(
                OrderAdjustment(
                    order_id=order.id,
                    order_item_id=item.id,
                    revision_number=revision_number,
                    kind="item_discount",
                    amount=item.item_discount_amount,
                    description="Item discount",
                    details={"order_item_id": str(item.id)},
                )
            )
    for kind, amount, rate, description in (
        ("order_discount", totals.order_discount, None, "Order discount"),
        ("service_charge", totals.service_charge, totals.service_charge_rate, "Service charge"),
        ("tax", totals.tax_amount, totals.tax_rate, "Tax"),
        ("delivery_fee", totals.delivery_fee, None, "Delivery fee"),
    ):
        if amount > ZERO:
            adjustments.append(
                OrderAdjustment(
                    order_id=order.id,
                    revision_number=revision_number,
                    kind=kind,
                    amount=amount,
                    rate=rate,
                    description=description,
                    details={},
                )
            )
    db.add_all(adjustments)


def persist_line(
    db: Session,
    order: RestaurantOrder,
    prepared: PreparedOrderLine,
) -> OrderItem:
    existing = prepared.existing
    if existing is not None and prepared.unchanged:
        return existing
    line = OrderItem(
        id=uuid.uuid4(),
        order=order,
        menu_item_id=prepared.source.menu_item_id,
        replaces_item_id=existing.id if existing is not None else None,
        name_lo_snapshot=prepared.name_lo,
        name_en_snapshot=prepared.name_en,
        image_url_snapshot=prepared.image_url,
        unit_price=prepared.unit_price,
        quantity=prepared.source.quantity,
        notes=prepared.source.notes,
        line_subtotal=prepared.line_subtotal,
        item_discount_amount=prepared.item_discount,
    )
    line.modifiers = [
        OrderItemModifier(
            modifier_option_id=modifier.modifier_option_id,
            group_name_lo_snapshot=modifier.group_name_lo,
            group_name_en_snapshot=modifier.group_name_en,
            name_lo_snapshot=modifier.name_lo,
            name_en_snapshot=modifier.name_en,
            unit_price=modifier.unit_price,
            quantity=modifier.quantity,
        )
        for modifier in prepared.modifiers
    ]
    db.add(line)
    db.flush()
    if existing is not None:
        existing.is_active = False
        existing.superseded_by_id = line.id
    return line


def validate_total_inputs(
    lines: list[PreparedOrderLine],
    *,
    order_discount: Decimal,
    service_charge_rate: Decimal,
    tax_rate: Decimal,
    delivery_fee: Decimal,
) -> None:
    try:
        totals = calculate_order_totals(
            [
                OrderLineAmounts(line.line_subtotal, line.item_discount)
                for line in lines
            ],
            order_discount=order_discount,
            service_charge_rate=service_charge_rate,
            tax_rate=tax_rate,
            delivery_fee=delivery_fee,
        )
        maximum = Decimal("9999999999.99")
        amount_values = [
            line.line_subtotal
            for line in lines
        ] + [
            line.item_discount
            for line in lines
        ] + [
            totals.subtotal,
            totals.item_discount_total,
            totals.order_discount,
            totals.service_charge,
            totals.tax_amount,
            totals.delivery_fee,
            totals.grand_total,
        ]
        if any(amount > maximum for amount in amount_values):
            raise ValueError("An order amount exceeds the supported monetary range")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    for line in lines:
        if line.item_discount > line.line_subtotal:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Item discount cannot exceed the line subtotal",
            )


def get_order_table(
    db: Session,
    user: User,
    branch: Branch,
    table_id: uuid.UUID,
) -> DiningTable:
    allowed_ids = {assignment.branch_id for assignment in user.user_branches}
    query = (
        select(DiningTable)
        .join(Branch, DiningTable.branch_id == Branch.id)
        .where(
            DiningTable.id == table_id,
            DiningTable.branch_id == branch.id,
            Branch.restaurant_id == user.restaurant_id,
        )
        .with_for_update(of=DiningTable)
    )
    if allowed_ids:
        query = query.where(DiningTable.branch_id.in_(allowed_ids))
    table = db.scalar(query)
    if table is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Table not found")
    if not table.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Table is inactive")
    return table


def find_or_open_table_session(
    db: Session,
    user: User,
    branch: Branch,
    payload: OrderCreate,
) -> DiningTableSession:
    assert payload.table_id is not None
    table = get_order_table(db, user, branch, payload.table_id)
    active_sessions = db.scalars(
        select(DiningTableSession)
        .where(
            DiningTableSession.table_id == table.id,
            DiningTableSession.closed_at.is_(None),
        )
        .with_for_update()
    ).all()
    if len(active_sessions) > 1:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Table has conflicting active sessions")
    active_session = active_sessions[0] if active_sessions else None
    if payload.table_session_id is not None:
        if active_session is None or active_session.id != payload.table_session_id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Table session is no longer active")
    if active_session is not None:
        if table.status != "occupied":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Table session status is inconsistent")
        return active_session
    if payload.table_session_id is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Table session is no longer active")
    if payload.party_size is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Party size is required for a new table session")
    return open_table_session_record(
        db,
        table,
        user,
        party_size=payload.party_size,
        customer_name=payload.customer_name,
        customer_phone=payload.customer_phone,
    )


def validate_order_contact(order_type: str, values: dict) -> None:
    if order_type == OrderType.DELIVERY.value:
        if not values.get("customer_name") or not values.get("customer_phone") or not values.get("delivery_address"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Delivery requires customer name, phone, and address",
            )
    elif values.get("delivery_address") or values.get("delivery_instructions"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Delivery details are only valid for delivery orders",
        )
    if order_type != OrderType.TAKEAWAY.value and values.get("pickup_notes"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Pickup notes are only valid for takeaway orders",
        )


def apply_item_inputs(
    db: Session,
    order: RestaurantOrder,
    branch: Branch,
    user: User,
    inputs: list[OrderItemInput],
) -> list[OrderItem]:
    existing_items = db.scalars(
        select(OrderItem)
        .options(selectinload(OrderItem.modifiers))
        .where(
            OrderItem.order_id == order.id,
            OrderItem.is_active.is_(True),
        )
        .with_for_update()
    ).all()
    by_id = {item.id: item for item in existing_items}
    used_ids: set[uuid.UUID] = set()
    result: list[OrderItem] = []
    for line_input in inputs:
        existing = None
        if line_input.order_item_id is not None:
            if line_input.order_item_id in used_ids:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="An order item may only be referenced once",
                )
            existing = by_id.get(line_input.order_item_id)
            if existing is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Order item not found in this active order",
                )
            used_ids.add(existing.id)
        prepared = prepare_order_line(db, line_input, branch, user, existing)
        line = persist_line(db, order, prepared)
        result.append(line)
    for existing in existing_items:
        if existing.id not in used_ids:
            existing.is_active = False
    return result


def commit_order(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint_name in {
            "uq_orders_branch_order_number",
            "uq_orders_branch_idempotency",
        }:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Order number or idempotency key already exists",
            ) from exc
        if constraint_name == "uq_dining_table_sessions_active_table":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Table already has an active session",
            ) from exc
        raise


@router.get("/context", response_model=OrderContextOut)
def get_order_context(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    permissions = get_user_permission_codes(current_user, db)
    return OrderContextOut(
        can_manage="orders.manage" in permissions,
        branch_scoped=bool(current_user.user_branches),
    )


@router.get("/branches", response_model=list[OrderBranchOut])
def list_order_branches(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    query = select(Branch).where(
        Branch.restaurant_id == current_user.restaurant_id,
        Branch.is_active.is_(True),
    )
    allowed_ids = {assignment.branch_id for assignment in current_user.user_branches}
    if allowed_ids:
        query = query.where(Branch.id.in_(allowed_ids))
    branches = db.scalars(query.order_by(Branch.name)).all()
    return [
        OrderBranchOut(
            id=branch.id,
            name=branch.name,
            code=branch.code,
            tax_rate=branch.tax_rate,
            service_charge_rate=branch.service_charge_rate,
        )
        for branch in branches
    ]


@router.patch("/branches/{branch_id}/settings", response_model=OrderBranchOut)
def update_order_settings(
    branch_id: uuid.UUID,
    payload: OrderSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
):
    branch = ensure_branch_access(db, current_user, branch_id, require_active=True, lock=True)
    branch.tax_rate = payload.tax_rate
    branch.service_charge_rate = payload.service_charge_rate
    audit(
        db,
        current_user,
        "orders.settings.updated",
        branch.id,
        payload.model_dump(mode="json"),
    )
    db.commit()
    db.refresh(branch)
    return OrderBranchOut(
        id=branch.id,
        name=branch.name,
        code=branch.code,
        tax_rate=branch.tax_rate,
        service_charge_rate=branch.service_charge_rate,
    )


@router.get("", response_model=list[OrderOut])
def list_orders(
    branch_id: uuid.UUID,
    status_filter: OrderStatus | None = Query(default=None, alias="status"),
    include_closed: bool = False,
    include_held: bool = True,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    ensure_branch_access(db, current_user, branch_id)
    query = (
        select(RestaurantOrder)
        .options(
            selectinload(RestaurantOrder.items).selectinload(OrderItem.modifiers),
            selectinload(RestaurantOrder.status_history),
            selectinload(RestaurantOrder.adjustments),
        )
        .where(RestaurantOrder.branch_id == branch_id)
    )
    if status_filter is not None:
        query = query.where(RestaurantOrder.status == status_filter.value)
    elif not include_closed:
        query = query.where(RestaurantOrder.status.notin_(CLOSED_STATUSES))
    if not include_held:
        query = query.where(RestaurantOrder.is_held.is_(False))
    orders = db.scalars(
        query.order_by(RestaurantOrder.created_at.desc()).limit(limit).offset(offset)
    ).unique().all()
    return [OrderOut.model_validate(order) for order in orders]


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreate,
    response: Response,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=8, max_length=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
):
    key = idempotency_key.strip()
    if not key:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Idempotency-Key cannot be blank")
    branch = ensure_branch_access(db, current_user, payload.branch_id, require_active=True, lock=True)
    canonical_request = serialize_request(payload)
    request_hash = hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
    previous = db.scalar(
        select(RestaurantOrder).where(
            RestaurantOrder.branch_id == branch.id,
            RestaurantOrder.idempotency_key == key,
        )
    )
    if previous is not None:
        if previous.request_hash != request_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency key was already used with a different order request",
            )
        response.status_code = status.HTTP_200_OK
        return get_order_output(db, current_user, previous.id)
    if any(item.order_item_id is not None for item in payload.items):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="New orders cannot reference existing order items",
        )

    validate_order_contact(
        payload.order_type.value,
        payload.model_dump(exclude={"items"}, exclude_unset=True),
    )
    prepared_lines = [
        prepare_order_line(db, item, branch, current_user)
        for item in payload.items
    ]
    validate_total_inputs(
        prepared_lines,
        order_discount=payload.order_discount,
        service_charge_rate=branch.service_charge_rate,
        tax_rate=branch.tax_rate,
        delivery_fee=payload.delivery_fee,
    )

    table_session = None
    if payload.order_type == OrderType.DINE_IN:
        table_session = find_or_open_table_session(db, current_user, branch, payload)

    branch.order_sequence += 1
    order = RestaurantOrder(
        id=uuid.uuid4(),
        branch_id=branch.id,
        table_session_id=table_session.id if table_session is not None else None,
        order_number=f"{branch.code}-{branch.order_sequence:06d}",
        order_type=payload.order_type.value,
        status=OrderStatus.DRAFT.value,
        payment_status="unpaid",
        revision_number=1,
        currency="LAK",
        customer_name=payload.customer_name,
        customer_phone=payload.customer_phone,
        pickup_notes=payload.pickup_notes,
        delivery_address=payload.delivery_address,
        delivery_instructions=payload.delivery_instructions,
        service_charge_rate=branch.service_charge_rate,
        tax_rate=branch.tax_rate,
        delivery_fee=payload.delivery_fee,
        idempotency_key=key,
        request_hash=request_hash,
        created_by=current_user.id,
        updated_by=current_user.id,
    )
    db.add(order)
    db.flush()
    lines = [persist_line(db, order, line) for line in prepared_lines]
    apply_order_totals(
        db,
        order,
        lines,
        order_discount=payload.order_discount,
        delivery_fee=payload.delivery_fee,
        revision_number=1,
    )
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=None,
            to_status=OrderStatus.DRAFT.value,
            changed_by=current_user.id,
        )
    )
    audit(
        db,
        current_user,
        "orders.created",
        order.id,
        {
            "order_number": order.order_number,
            "order_type": order.order_type,
            "branch_id": str(branch.id),
            "table_session_id": str(order.table_session_id) if order.table_session_id else None,
        },
    )
    sync_order_stock_reservations(db, order, current_user)
    commit_order(db)
    return get_order_output(db, current_user, order.id)


@router.put("/{order_id}", response_model=OrderOut)
def update_order(
    order_id: uuid.UUID,
    payload: OrderUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
):
    order = order_query(db, current_user, order_id, lock=True)
    if order.status not in EDITABLE_STATUSES or order.is_held:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Resume the order before editing, or the order is no longer editable",
        )
    branch = ensure_branch_access(db, current_user, order.branch_id, require_active=True)
    before = order_snapshot(order)
    changes = payload.model_dump(exclude_unset=True, exclude={"items", "edit_reason"})
    for field in (
        "customer_name",
        "customer_phone",
        "pickup_notes",
        "delivery_address",
        "delivery_instructions",
        "delivery_fee",
        "order_discount",
    ):
        if field in changes:
            setattr(order, field, changes[field])

    validate_order_contact(
        order.order_type,
        {
            "customer_name": order.customer_name,
            "customer_phone": order.customer_phone,
            "pickup_notes": order.pickup_notes,
            "delivery_address": order.delivery_address,
            "delivery_instructions": order.delivery_instructions,
        },
    )
    if order.order_type != OrderType.DELIVERY.value and order.delivery_fee != ZERO:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Delivery fee is only valid for delivery orders",
        )

    if order.order_type == OrderType.DINE_IN.value:
        session_record = db.scalar(
            select(DiningTableSession)
            .where(
                DiningTableSession.id == order.table_session_id,
                DiningTableSession.closed_at.is_(None),
            )
            .with_for_update()
        )
        if session_record is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Table session is no longer active")
        if "party_size" in changes:
            table = db.scalar(
                select(DiningTable)
                .where(DiningTable.id == session_record.table_id)
                .with_for_update()
            )
            if table is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Table not found")
            if changes["party_size"] > table.capacity:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Party size exceeds table capacity",
                )
            session_record.party_size = changes["party_size"]
        if "customer_name" in changes:
            session_record.customer_name = changes["customer_name"]
        if "customer_phone" in changes:
            session_record.customer_phone = changes["customer_phone"]
    elif "party_size" in changes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Party size is only valid for dine-in orders",
        )

    if payload.items is not None:
        apply_item_inputs(db, order, branch, current_user, payload.items)
        db.flush()
    current_lines = db.scalars(
        select(OrderItem)
        .where(OrderItem.order_id == order.id, OrderItem.is_active.is_(True))
        .order_by(OrderItem.created_at, OrderItem.id)
    ).all()
    if not current_lines:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="An order must contain at least one active item")
    validate_total_inputs(
        [
            PreparedOrderLine(
                source=OrderItemInput(
                    menu_item_id=item.menu_item_id,
                    quantity=item.quantity,
                    notes=item.notes,
                    item_discount_amount=item.item_discount_amount,
                ),
                name_lo=item.name_lo_snapshot,
                name_en=item.name_en_snapshot,
                image_url=item.image_url_snapshot,
                unit_price=item.unit_price,
                line_subtotal=item.line_subtotal,
                item_discount=item.item_discount_amount,
                modifiers=(),
                existing=item,
                unchanged=True,
            )
            for item in current_lines
        ],
        order_discount=order.order_discount,
        service_charge_rate=order.service_charge_rate,
        tax_rate=order.tax_rate,
        delivery_fee=order.delivery_fee,
    )
    order.revision_number += 1
    order.updated_by = current_user.id
    apply_order_totals(
        db,
        order,
        current_lines,
        order_discount=order.order_discount,
        delivery_fee=order.delivery_fee,
        revision_number=order.revision_number,
    )
    db.flush()
    db.add(
        OrderEditHistory(
            order_id=order.id,
            revision_number=order.revision_number,
            reason=payload.edit_reason,
            before_snapshot=before,
            after_snapshot=order_snapshot(order),
            changed_by=current_user.id,
        )
    )
    audit(
        db,
        current_user,
        "orders.updated",
        order.id,
        {
            "revision_number": order.revision_number,
            "reason": payload.edit_reason,
            "status": order.status,
        },
    )
    sync_order_stock_reservations(db, order, current_user)
    commit_order(db)
    return get_order_output(db, current_user, order.id)


@router.post("/{order_id}/hold", response_model=OrderOut)
def hold_order(
    order_id: uuid.UUID,
    payload: OrderHoldUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
):
    order = order_query(db, current_user, order_id, lock=True)
    if order.status != OrderStatus.DRAFT.value or order.is_held:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only an unheld draft can be held")
    order.is_held = True
    order.updated_by = current_user.id
    audit(
        db,
        current_user,
        "orders.held",
        order.id,
        {"reason": payload.reason},
    )
    commit_order(db)
    return get_order_output(db, current_user, order.id)


@router.post("/{order_id}/resume", response_model=OrderOut)
def resume_order(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
):
    order = order_query(db, current_user, order_id, lock=True)
    if order.status != OrderStatus.DRAFT.value or not order.is_held:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Order is not held")
    order.is_held = False
    order.updated_by = current_user.id
    audit(db, current_user, "orders.resumed", order.id, {})
    commit_order(db)
    return get_order_output(db, current_user, order.id)


def station_for_item(db: Session, branch_id: uuid.UUID, item_id: uuid.UUID) -> uuid.UUID | None:
    assignment = db.get(MenuItemKitchenStation, (item_id, branch_id))
    if assignment is not None:
        station = db.get(KitchenStation, assignment.station_id)
        if station is not None and station.is_active:
            return station.id
    item = db.get(MenuItem, item_id)
    if item is None:
        return None
    category_assignment = db.get(MenuCategoryKitchenStation, (item.category_id, branch_id))
    if category_assignment is None:
        return None
    station = db.get(KitchenStation, category_assignment.station_id)
    return station.id if station is not None and station.is_active else None


def make_kitchen_tickets(
    db: Session,
    order: RestaurantOrder,
    user: User,
    *,
    cancel_active_items: bool = False,
    cancellation_reason: str | None = None,
) -> list[KitchenTicket]:
    items = db.scalars(
        select(OrderItem)
        .where(OrderItem.order_id == order.id)
        .with_for_update()
    ).all()
    pending: dict[uuid.UUID | None, list[tuple[OrderItem, str]]] = {}
    voided_item_ids: list[uuid.UUID] = []
    for item in items:
        if item.is_active and item.kitchen_submitted_at is None and not cancel_active_items:
            station_id = station_for_item(db, order.branch_id, item.menu_item_id)
            pending.setdefault(station_id, []).append((item, "add"))
        elif (
            item.kitchen_submitted_at is not None
            and item.kitchen_voided_at is None
            and (not item.is_active or cancel_active_items)
        ):
            previous_station = db.scalar(
                select(KitchenTicket.station_id)
                .join(KitchenTicketItem, KitchenTicketItem.ticket_id == KitchenTicket.id)
                .where(
                    KitchenTicketItem.order_item_id == item.id,
                    KitchenTicketItem.action == "add",
                )
                .order_by(KitchenTicket.created_at)
                .limit(1)
            )
            pending.setdefault(previous_station, []).append((item, "void"))
            voided_item_ids.append(item.id)

    created: list[KitchenTicket] = []
    now = datetime.now(timezone.utc)
    if voided_item_ids:
        previous_ticket_items = db.scalars(
            select(KitchenTicketItem)
            .where(
                KitchenTicketItem.order_item_id.in_(voided_item_ids),
                KitchenTicketItem.action == "add",
            )
            .with_for_update()
        ).all()
        affected_ticket_ids: set[uuid.UUID] = set()
        for previous_item in previous_ticket_items:
            if previous_item.status not in {"served", "cancelled"}:
                record_item_status(
                    db,
                    previous_item,
                    "cancelled",
                    user.id,
                    cancellation_reason or "Order item changed or removed",
                )
                affected_ticket_ids.add(previous_item.ticket_id)
        if affected_ticket_ids:
            db.flush()
            for ticket_id in affected_ticket_ids:
                previous_ticket = db.scalar(
                    select(KitchenTicket).where(KitchenTicket.id == ticket_id).with_for_update()
                )
                if previous_ticket is None:
                    continue
                previous_items = db.scalars(
                    select(KitchenTicketItem).where(KitchenTicketItem.ticket_id == ticket_id)
                ).all()
                next_status = status_after_item_change(previous_ticket.status, previous_items)
                record_ticket_status(
                    db,
                    previous_ticket,
                    next_status,
                    user.id,
                    cancellation_reason or "Order item changed or removed",
                )
                record_kitchen_event(
                    db,
                    order.branch_id,
                    previous_ticket.station_id,
                    "ticket.updated",
                    {
                        "ticket_id": str(previous_ticket.id),
                        "order_id": str(order.id),
                        "status": previous_ticket.status,
                        "item_cancelled": True,
                    },
                )
    for station_id, entries in pending.items():
        latest_submission = db.scalar(
            select(func.max(KitchenTicket.submission_number)).where(
                KitchenTicket.order_id == order.id,
                KitchenTicket.station_id == station_id,
            )
        ) or 0
        ticket = KitchenTicket(
            id=uuid.uuid4(),
            order_id=order.id,
            station_id=station_id,
            submission_number=latest_submission + 1,
            status="cancelled" if all(action == "void" for _, action in entries) else "pending",
            submitted_by=user.id,
        )
        db.add(ticket)
        db.flush()
        db.add(
            KitchenTicketStatusHistory(
                ticket_id=ticket.id,
                from_status=None,
                to_status=ticket.status,
                reason="POS order submission",
                changed_by=user.id,
            )
        )
        for item, action in entries:
            item_status = "cancelled" if action == "void" else "pending"
            ticket_item = KitchenTicketItem(
                id=uuid.uuid4(),
                ticket_id=ticket.id,
                order_item_id=item.id,
                action=action,
                status=item_status,
                action_reason=(
                    cancellation_reason or "Order item changed or removed"
                    if action == "void"
                    else None
                ),
                name_lo_snapshot=item.name_lo_snapshot,
                name_en_snapshot=item.name_en_snapshot,
                quantity=item.quantity,
                notes=item.notes,
            )
            db.add(ticket_item)
            db.flush([ticket_item])
            db.add(
                KitchenItemStatusHistory(
                    ticket_item_id=ticket_item.id,
                    from_status=None,
                    to_status=item_status,
                    reason=(
                        cancellation_reason or "Order item changed or removed"
                        if action == "void"
                        else "POS order submission"
                    ),
                    changed_by=user.id,
                )
            )
            if action == "add":
                item.kitchen_submitted_at = now
            else:
                item.kitchen_voided_at = now
        record_kitchen_event(
            db,
            order.branch_id,
            station_id,
            "ticket.created",
            {
                "ticket_id": str(ticket.id),
                "order_id": str(order.id),
                "status": ticket.status,
            },
        )
        created.append(ticket)
    return created


def kitchen_ticket_outputs(db: Session, order: RestaurantOrder) -> list[KitchenTicketOut]:
    tickets = db.scalars(
        select(KitchenTicket)
        .where(KitchenTicket.order_id == order.id)
        .order_by(KitchenTicket.created_at, KitchenTicket.submission_number)
    ).all()
    ticket_ids = [ticket.id for ticket in tickets]
    items = db.scalars(
        select(KitchenTicketItem)
        .where(KitchenTicketItem.ticket_id.in_(ticket_ids))
        .order_by(KitchenTicketItem.created_at)
    ).all() if ticket_ids else []
    items_by_ticket: dict[uuid.UUID, list[KitchenTicketItem]] = {}
    for item in items:
        items_by_ticket.setdefault(item.ticket_id, []).append(item)
    return [
        KitchenTicketOut.model_validate(
            {
                **{
                    "id": ticket.id,
                    "order_id": ticket.order_id,
                    "station_id": ticket.station_id,
                    "submission_number": ticket.submission_number,
                    "submitted_by": ticket.submitted_by,
                    "created_at": ticket.created_at,
                    "status": ticket.status,
                },
                "items": items_by_ticket.get(ticket.id, []),
            }
        )
        for ticket in tickets
    ]


@router.post("/{order_id}/send-to-kitchen", response_model=list[KitchenTicketOut])
def send_order_to_kitchen(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
):
    order = order_query(db, current_user, order_id, lock=True)
    if order.is_held or order.status in {
        OrderStatus.READY.value,
        OrderStatus.SERVED.value,
        OrderStatus.COMPLETED.value,
        OrderStatus.CANCELLED.value,
    }:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Order cannot be sent to the kitchen")
    if order.status == OrderStatus.DRAFT.value:
        add_order_status(db, order, current_user, OrderStatus.CONFIRMED)
    if order.status == OrderStatus.CONFIRMED.value:
        add_order_status(db, order, current_user, OrderStatus.SENT_TO_KITCHEN)
    tickets = make_kitchen_tickets(db, order, current_user)
    if order.submitted_at is None:
        order.submitted_at = datetime.now(timezone.utc)
    order.updated_by = current_user.id
    audit(
        db,
        current_user,
        "orders.sent_to_kitchen",
        order.id,
        {"ticket_count": len(tickets)},
    )
    commit_order(db)
    return kitchen_ticket_outputs(db, order)


@router.post("/{order_id}/cancel", response_model=OrderOut)
def cancel_order(
    order_id: uuid.UUID,
    payload: OrderCancelInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
):
    order = order_query(db, current_user, order_id, lock=True)
    if order.status in CLOSED_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Order is already closed")
    if order.payment_status != "unpaid":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Paid orders require payment reconciliation before cancellation")
    make_kitchen_tickets(
        db,
        order,
        current_user,
        cancel_active_items=True,
        cancellation_reason=payload.reason,
    )
    add_order_status(db, order, current_user, OrderStatus.CANCELLED, payload.reason)
    order.is_held = False
    order.cancelled_at = datetime.now(timezone.utc)
    order.cancellation_reason = payload.reason
    order.updated_by = current_user.id
    db.add(
        OrderCancellation(
            order_id=order.id,
            reason=payload.reason,
            cancelled_by=current_user.id,
        )
    )
    audit(
        db,
        current_user,
        "orders.cancelled",
        order.id,
        {"reason": payload.reason},
    )
    notify_order_viewers(
        db,
        branch_id=order.branch_id,
        kind="order_cancelled",
        dedupe_key=f"order-cancelled:{order.id}",
        message=f"Order {order.order_number} was cancelled",
        details={"order_number": order.order_number, "reason": payload.reason},
        order_id=order.id,
    )
    commit_order(db)
    return get_order_output(db, current_user, order.id)


@router.post("/{order_id}/status", response_model=OrderOut)
def transition_order_status(
    order_id: uuid.UUID,
    payload: OrderStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
):
    order = order_query(db, current_user, order_id, lock=True)
    if payload.status in {OrderStatus.CANCELLED, OrderStatus.SENT_TO_KITCHEN}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Use the dedicated cancellation or kitchen submission operation",
        )
    add_order_status(db, order, current_user, payload.status, payload.reason)
    order.updated_by = current_user.id
    audit(
        db,
        current_user,
        "orders.status_changed",
        order.id,
        {"to_status": payload.status.value, "reason": payload.reason},
    )
    commit_order(db)
    return get_order_output(db, current_user, order.id)


@router.get("/{order_id}/kitchen-tickets", response_model=list[KitchenTicketOut])
def get_order_kitchen_tickets(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    order = order_query(db, current_user, order_id)
    return kitchen_ticket_outputs(db, order)


@router.get("/kitchen-stations", response_model=list[KitchenStationOut])
def list_kitchen_stations(
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    ensure_branch_access(db, current_user, branch_id)
    return db.scalars(
        select(KitchenStation)
        .where(KitchenStation.branch_id == branch_id, KitchenStation.is_active.is_(True))
        .order_by(KitchenStation.name_en)
    ).all()


@router.post(
    "/kitchen-stations",
    response_model=KitchenStationOut,
    status_code=status.HTTP_201_CREATED,
)
def create_kitchen_station(
    payload: KitchenStationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
):
    ensure_branch_access(db, current_user, payload.branch_id, require_active=True)
    station = KitchenStation(
        branch_id=payload.branch_id,
        name_lo=payload.name_lo,
        name_en=payload.name_en,
    )
    db.add(station)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint_name == "uq_kitchen_station_branch_name":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Kitchen station already exists") from exc
        raise
    db.refresh(station)
    return station


@router.put("/menu-items/{menu_item_id}/station", response_model=KitchenStationOut | None)
def assign_menu_item_station(
    menu_item_id: uuid.UUID,
    payload: MenuItemStationUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
):
    branch = ensure_branch_access(db, current_user, payload.branch_id, require_active=True)
    item = db.scalar(
        select(MenuItem).where(
            MenuItem.id == menu_item_id,
            MenuItem.restaurant_id == current_user.restaurant_id,
        )
    )
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Menu item not found")
    mapping = db.get(MenuItemKitchenStation, (item.id, branch.id))
    if payload.station_id is None:
        if mapping is not None:
            db.delete(mapping)
        audit(db, current_user, "orders.menu_station.cleared", item.id, {"branch_id": str(branch.id)})
        db.commit()
        return None
    station = db.scalar(
        select(KitchenStation).where(
            KitchenStation.id == payload.station_id,
            KitchenStation.branch_id == branch.id,
            KitchenStation.is_active.is_(True),
        )
    )
    if station is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kitchen station not found")
    if mapping is None:
        mapping = MenuItemKitchenStation(
            menu_item_id=item.id,
            branch_id=branch.id,
            station_id=station.id,
        )
        db.add(mapping)
    else:
        mapping.station_id = station.id
    audit(
        db,
        current_user,
        "orders.menu_station.assigned",
        item.id,
        {"branch_id": str(branch.id), "station_id": str(station.id)},
    )
    db.commit()
    return station


@router.get("/{order_id}", response_model=OrderOut)
def get_order_detail(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    return get_order_output(db, current_user, order_id)


@router.get("/{order_id}/edit-history", response_model=list[OrderEditHistoryOut])
def get_order_edit_history(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    order = order_query(db, current_user, order_id)
    return db.scalars(
        select(OrderEditHistory)
        .where(OrderEditHistory.order_id == order.id)
        .order_by(OrderEditHistory.revision_number)
    ).all()

@router.post("/{order_id}/pay", response_model=OrderPaymentOut, status_code=status.HTTP_201_CREATED)
def pay_order(
    order_id: uuid.UUID,
    payload: OrderPaymentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    order = order_query(db, current_user, order_id, lock=True)
    payment_attempt = None
    request_hash = hashlib.sha256(
        json.dumps(
            {"order_id": str(order_id), **payload.model_dump(mode="json")},
            sort_keys=True,
            default=str,
        ).encode("utf-8")
    ).hexdigest()
    if idempotency_key:
        clean_key = idempotency_key.strip()
        if not clean_key:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Idempotency-Key cannot be empty")
        payment_attempt = db.scalar(
            select(PaymentAttempt)
            .where(
                PaymentAttempt.restaurant_id == current_user.restaurant_id,
                PaymentAttempt.operation_key == clean_key,
            )
            .with_for_update()
        )
        if payment_attempt is not None:
            if payment_attempt.request_hash != request_hash:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Idempotency key reused with a different payment")
            if payment_attempt.status == "processing":
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Payment attempt is still processing")
            if payment_attempt.status == "failed":
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Previous payment attempt failed")
            existing_payment = db.get(OrderPayment, payment_attempt.result_payment_id)
            if existing_payment is None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Idempotent payment result is unavailable")
            return OrderPaymentOut(
                id=existing_payment.id,
                order_id=existing_payment.order_id,
                order_number=order.order_number,
                payment_method=PaymentMethod(existing_payment.payment_method),
                amount_due=existing_payment.amount_due,
                amount_received=existing_payment.amount_received,
                change_amount=existing_payment.change_amount,
                reference_no=existing_payment.reference_no,
                paid_at=existing_payment.paid_at,
            )
    if order.status == OrderStatus.CANCELLED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot pay a cancelled order",
        )
    if order.payment_status == "paid":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Order is already paid",
        )

    amount_due = money(order.grand_total)
    amount_received = (
        money(payload.amount_received)
        if payload.payment_method == PaymentMethod.CASH
        else amount_due
    )
    if amount_received < amount_due:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Amount received is less than the grand total",
        )
    change_amount = money(amount_received - amount_due)

    if idempotency_key:
        payment_attempt = PaymentAttempt(
            restaurant_id=current_user.restaurant_id,
            branch_id=order.branch_id,
            order_id=order.id,
            operation_key=idempotency_key.strip(),
            request_hash=request_hash,
            status="processing",
            created_by=current_user.id,
        )
        db.add(payment_attempt)
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency key is already in use",
            ) from exc

    payment = OrderPayment(
        id=uuid.uuid4(),
        order_id=order.id,
        payment_method=payload.payment_method.value,
        amount_due=amount_due,
        amount_received=amount_received,
        change_amount=change_amount,
        reference_no=payload.reference_no.strip() if payload.reference_no else None,
        paid_by=current_user.id,
        paid_at=datetime.now(timezone.utc),
    )
    db.add(payment)

    order.payment_status = "paid"
    order.is_held = False
    order.updated_by = current_user.id

    if order.status == OrderStatus.SERVED.value:
        order.status = OrderStatus.COMPLETED.value
        db.add(
            OrderStatusHistory(
                order_id=order.id,
                from_status=OrderStatus.SERVED.value,
                to_status=OrderStatus.COMPLETED.value,
                reason="Order paid and served at POS",
                changed_by=current_user.id,
            )
        )
        deduct_completed_order_stock(db, order, current_user)

    deduct_completed_order_stock(db, order, current_user)

    if (
        payload.close_table_session
        and order.order_type == OrderType.DINE_IN.value
        and order.table_session_id is not None
    ):
        session_record = db.scalar(
            select(DiningTableSession)
            .where(
                DiningTableSession.id == order.table_session_id,
                DiningTableSession.closed_at.is_(None),
            )
            .with_for_update()
        )
        if session_record is not None:
            session_record.closed_at = datetime.now(timezone.utc)
            session_record.closed_by = current_user.id

            table = db.scalar(
                select(DiningTable)
                .where(DiningTable.id == session_record.table_id)
                .with_for_update()
            )
            if table is not None:
                from_table_status = table.status
                table.status = "cleaning"
                db.add(
                    DiningTableStatusHistory(
                        table_id=table.id,
                        session_id=session_record.id,
                        from_status=from_table_status,
                        to_status="cleaning",
                        reason="Closed after POS payment",
                        changed_by=current_user.id,
                    )
                )
            db.add(
                DiningTableSessionHistory(
                    session_id=session_record.id,
                    action="closed",
                    from_table_id=session_record.table_id,
                    to_table_id=None,
                    actor_id=current_user.id,
                    details={"order_id": str(order.id), "order_number": order.order_number},
                )
            )

    audit(
        db,
        current_user,
        "orders.paid",
        order.id,
        {
            "order_number": order.order_number,
            "payment_method": payload.payment_method.value,
            "amount_due": str(amount_due),
            "amount_received": str(amount_received),
            "change_amount": str(change_amount),
            "reference_no": payment.reference_no,
        },
    )
    if payload.payment_method == PaymentMethod.CASH:
        open_shift = db.scalar(
            select(CashShift)
            .where(CashShift.branch_id == order.branch_id, CashShift.status == "open")
            .with_for_update()
        )
        if open_shift is not None:
            sale_dedupe = f"payment-cash:{payment.id}"
            db.add(
                CashTransaction(
                    restaurant_id=current_user.restaurant_id,
                    branch_id=order.branch_id,
                    shift_id=open_shift.id,
                    transaction_type="cash_sale",
                    direction="in",
                    amount=amount_due,
                    dedupe_key=sale_dedupe,
                    reference_type="order_payment",
                    reference_id=payment.id,
                    reason=f"Cash payment for order {order.order_number}",
                    created_by=current_user.id,
                )
            )
    if payment_attempt is not None:
        payment_attempt.status = "completed"
        payment_attempt.result_payment_id = payment.id
        payment_attempt.updated_at = datetime.now(timezone.utc)
    commit_order(db)
    db.refresh(payment)

    return OrderPaymentOut(
        id=payment.id,
        order_id=payment.order_id,
        order_number=order.order_number,
        payment_method=PaymentMethod(payment.payment_method),
        amount_due=payment.amount_due,
        amount_received=payment.amount_received,
        change_amount=payment.change_amount,
        reference_no=payment.reference_no,
        paid_at=payment.paid_at,
    )
