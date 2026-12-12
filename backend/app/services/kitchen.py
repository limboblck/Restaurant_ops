import uuid

from sqlalchemy import exists, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import (
    KitchenEvent,
    KitchenItemStatusHistory,
    KitchenNotification,
    KitchenTicket,
    KitchenTicketStatusHistory,
    KitchenTicketItem,
    OrderItem,
    OrderStatusHistory,
    Permission,
    RestaurantOrder,
    RolePermission,
    User,
    UserBranch,
    UserRole,
)


KITCHEN_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"acknowledged", "preparing", "cancelled"},
    "acknowledged": {"preparing", "cancelled"},
    "preparing": {"ready", "cancelled"},
    "ready": {"served", "cancelled"},
    "served": set(),
    "cancelled": set(),
}
KITCHEN_STATUS_ORDER = {
    "pending": 0,
    "acknowledged": 1,
    "preparing": 2,
    "ready": 3,
    "served": 4,
}


def record_kitchen_event(
    db: Session,
    branch_id: uuid.UUID,
    station_id: uuid.UUID | None,
    event_type: str,
    payload: dict,
) -> None:
    db.add(
        KitchenEvent(
            branch_id=branch_id,
            station_id=station_id,
            event_type=event_type,
            payload=payload,
        )
    )


def notify_order_viewers(
    db: Session,
    *,
    branch_id: uuid.UUID,
    kind: str,
    dedupe_key: str,
    message: str,
    details: dict,
    order_id: uuid.UUID | None = None,
    ticket_id: uuid.UUID | None = None,
    ticket_item_id: uuid.UUID | None = None,
) -> None:
    permitted_users = (
        select(UserRole.user_id)
        .join(RolePermission, RolePermission.role_id == UserRole.role_id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(Permission.code.in_(("orders.view", "orders.manage")))
    )
    users_with_branch = select(UserBranch.user_id).where(UserBranch.branch_id == branch_id)
    users_without_branch_assignments = select(User.id).where(
        ~exists(select(UserBranch.user_id).where(UserBranch.user_id == User.id))
    )
    recipients = db.scalars(
        select(User.id).where(
            User.is_active.is_(True),
            User.id.in_(permitted_users),
            or_(User.id.in_(users_with_branch), User.id.in_(users_without_branch_assignments)),
        )
    ).all()
    if not recipients:
        return

    statement = insert(KitchenNotification).values(
        [
            {
                "id": uuid.uuid4(),
                "user_id": user_id,
                "branch_id": branch_id,
                "order_id": order_id,
                "ticket_id": ticket_id,
                "ticket_item_id": ticket_item_id,
                "kind": kind,
                "dedupe_key": dedupe_key,
                "message": message,
                "details": details,
            }
            for user_id in recipients
        ]
    )
    db.execute(
        statement.on_conflict_do_nothing(
            index_elements=[KitchenNotification.user_id, KitchenNotification.dedupe_key]
        )
    )


def record_ticket_status(
    db: Session,
    ticket: KitchenTicket,
    next_status: str,
    changed_by: uuid.UUID,
    reason: str | None,
) -> bool:
    if ticket.status == next_status:
        return False
    previous_status = ticket.status
    ticket.status = next_status
    db.add(
        KitchenTicketStatusHistory(
            ticket_id=ticket.id,
            from_status=previous_status,
            to_status=next_status,
            reason=reason,
            changed_by=changed_by,
        )
    )
    return True


def record_item_status(
    db: Session,
    item: KitchenTicketItem,
    next_status: str,
    changed_by: uuid.UUID,
    reason: str | None,
) -> bool:
    if item.status == next_status:
        return False
    previous_status = item.status
    item.status = next_status
    db.add(
        KitchenItemStatusHistory(
            ticket_item_id=item.id,
            from_status=previous_status,
            to_status=next_status,
            reason=reason,
            changed_by=changed_by,
        )
    )
    return True


def derived_ticket_status(items: list[KitchenTicketItem]) -> str:
    active = [
        item.status
        for item in items
        if item.action == "add" and item.status != "cancelled"
    ]
    if not active:
        return "cancelled"
    if all(state == "served" for state in active):
        return "served"
    if all(state in {"ready", "served"} for state in active):
        return "ready"
    if "preparing" in active:
        return "preparing"
    if "acknowledged" in active:
        return "acknowledged"
    return "pending"


def status_after_item_change(current_status: str, items: list[KitchenTicketItem]) -> str:
    candidate = derived_ticket_status(items)
    if candidate != "cancelled" and KITCHEN_STATUS_ORDER.get(candidate, 0) < KITCHEN_STATUS_ORDER.get(current_status, 0):
        return current_status
    return candidate


def update_order_progress(db: Session, order_id: uuid.UUID, changed_by: uuid.UUID) -> str | None:
    order = db.scalar(select(RestaurantOrder).where(RestaurantOrder.id == order_id).with_for_update())
    if order is None or order.status not in {"sent_to_kitchen", "preparing"}:
        return None

    active_item_ids = set(
        db.scalars(
            select(OrderItem.id).where(
                OrderItem.order_id == order.id,
                OrderItem.is_active.is_(True),
            )
        ).all()
    )
    if not active_item_ids:
        return None
    item_states = db.execute(
        select(KitchenTicketItem.order_item_id, KitchenTicketItem.status)
        .join(KitchenTicket, KitchenTicket.id == KitchenTicketItem.ticket_id)
        .where(
            KitchenTicket.order_id == order.id,
            KitchenTicketItem.action == "add",
            KitchenTicketItem.order_item_id.in_(active_item_ids),
        )
        .order_by(KitchenTicketItem.created_at.desc())
    ).all()
    latest_states: dict[uuid.UUID, str] = {}
    for item_id, state in item_states:
        latest_states.setdefault(item_id, state)
    if not active_item_ids.issubset(latest_states):
        return None

    any_preparing = any(state in {"acknowledged", "preparing"} for state in latest_states.values())
    all_ready = all(state in {"ready", "served"} for state in latest_states.values())
    next_status = "ready" if all_ready else "preparing" if any_preparing else None
    if next_status is None or next_status == order.status:
        return None
    previous_status = order.status
    order.status = next_status
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=previous_status,
            to_status=next_status,
            reason="Kitchen workflow update",
            changed_by=changed_by,
        )
    )
    if next_status == "ready":
        notify_order_viewers(
            db,
            branch_id=order.branch_id,
            kind="order_ready",
            dedupe_key=f"order-ready:{order.id}",
            message=f"Order {order.order_number} is ready",
            details={"order_number": order.order_number},
            order_id=order.id,
        )
    return next_status
