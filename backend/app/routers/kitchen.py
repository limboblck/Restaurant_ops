import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.database import SessionLocal, get_db
from app.dependencies import get_current_user, get_user_permission_codes
from app.models import (
    AuditLog,
    Branch,
    DiningTable,
    DiningTableSession,
    KitchenEvent,
    KitchenItemStatusHistory,
    KitchenNotification,
    KitchenStation,
    KitchenStationUser,
    KitchenTicket,
    KitchenTicketItem,
    KitchenTicketStatusHistory,
    MenuCategory,
    MenuCategoryKitchenStation,
    MenuItem,
    MenuItemKitchenStation,
    OrderItem,
    RestaurantOrder,
    User,
    UserBranch,
)
from app.schemas import (
    KitchenBranchOut,
    KitchenContextOut,
    KitchenBranchSettingsUpdate,
    KitchenNotificationOut,
    KitchenStationCreate,
    KitchenStationOut,
    KitchenStationRoutingOut,
    KitchenStationUpdate,
    KitchenStationUserOut,
    KitchenStatus,
    KitchenStatusUpdate,
    KitchenTicketDisplayOut,
    KitchenTicketItemDisplayOut,
    KitchenTicketModifierOut,
)
from app.security import decode_access_token
from app.services.kitchen import (
    KITCHEN_TRANSITIONS,
    notify_order_viewers,
    record_item_status,
    record_kitchen_event,
    record_ticket_status,
    status_after_item_change,
    update_order_progress,
)

router = APIRouter(prefix="/api/kitchen", tags=["Kitchen Display"])


def has_kitchen_access(user: User, db: Session) -> bool:
    return bool(get_user_permission_codes(user, db) & {"kitchen.view", "kitchen.manage"})


def has_kitchen_management(user: User, db: Session) -> bool:
    return "kitchen.manage" in get_user_permission_codes(user, db)


def require_kitchen_access(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    if not has_kitchen_access(current_user, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Kitchen permission required")
    return current_user


def require_kitchen_management(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    if not has_kitchen_management(current_user, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Kitchen management permission required")
    return current_user


def ensure_branch_access(db: Session, user: User, branch_id: uuid.UUID, *, active: bool = True) -> Branch:
    allowed_branch_ids = {item.branch_id for item in user.user_branches}
    query = select(Branch).where(Branch.id == branch_id, Branch.restaurant_id == user.restaurant_id)
    if allowed_branch_ids:
        query = query.where(Branch.id.in_(allowed_branch_ids))
    branch = db.scalar(query)
    if branch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    if active and not branch.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Branch is inactive")
    return branch


def assigned_station_ids(db: Session, user: User, branch_id: uuid.UUID) -> set[uuid.UUID]:
    return set(
        db.scalars(
            select(KitchenStationUser.station_id).where(
                KitchenStationUser.user_id == user.id,
                KitchenStationUser.branch_id == branch_id,
            )
        ).all()
    )


def ensure_station_access(
    db: Session,
    user: User,
    branch_id: uuid.UUID,
    station_id: uuid.UUID | None,
    *,
    manager: bool = False,
) -> KitchenStation | None:
    ensure_branch_access(db, user, branch_id)
    if station_id is None:
        if manager or has_kitchen_management(user, db):
            return None
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unassigned kitchen tickets are restricted")
    station = db.scalar(
        select(KitchenStation).where(
            KitchenStation.id == station_id,
            KitchenStation.branch_id == branch_id,
        )
    )
    if station is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kitchen station not found")
    if not (manager or has_kitchen_management(user, db)) and station_id not in assigned_station_ids(db, user, branch_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Kitchen station access denied")
    return station


def add_audit(
    db: Session,
    user: User,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID,
    details: dict,
) -> None:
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


def ticket_rows_query():
    return (
        select(KitchenTicket, RestaurantOrder, Branch, KitchenStation, DiningTable)
        .join(RestaurantOrder, RestaurantOrder.id == KitchenTicket.order_id)
        .join(Branch, Branch.id == RestaurantOrder.branch_id)
        .outerjoin(KitchenStation, KitchenStation.id == KitchenTicket.station_id)
        .outerjoin(DiningTableSession, DiningTableSession.id == RestaurantOrder.table_session_id)
        .outerjoin(DiningTable, DiningTable.id == DiningTableSession.table_id)
    )


def ticket_output(db: Session, ticket_id: uuid.UUID) -> KitchenTicketDisplayOut:
    row = db.execute(
        ticket_rows_query().where(KitchenTicket.id == ticket_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kitchen ticket not found")
    ticket, order, branch, station, table = row
    ticket_items = db.scalars(
        select(KitchenTicketItem)
        .where(KitchenTicketItem.ticket_id == ticket.id)
        .options(selectinload(KitchenTicketItem.order_item).selectinload(OrderItem.modifiers))
        .order_by(KitchenTicketItem.created_at, KitchenTicketItem.id)
    ).all()
    item_ids = [item.id for item in ticket_items]
    item_histories = db.scalars(
        select(KitchenItemStatusHistory)
        .where(KitchenItemStatusHistory.ticket_item_id.in_(item_ids))
        .order_by(KitchenItemStatusHistory.created_at, KitchenItemStatusHistory.id)
    ).all() if item_ids else []
    ticket_histories = db.scalars(
        select(KitchenTicketStatusHistory)
        .where(KitchenTicketStatusHistory.ticket_id == ticket.id)
        .order_by(KitchenTicketStatusHistory.created_at, KitchenTicketStatusHistory.id)
    ).all()
    histories_by_item: dict[uuid.UUID, list[KitchenItemStatusHistory]] = {}
    for history in item_histories:
        histories_by_item.setdefault(history.ticket_item_id, []).append(history)
    now = datetime.now(timezone.utc)
    elapsed = max(0, int((now - ticket.created_at).total_seconds()))
    return KitchenTicketDisplayOut.model_validate(
        {
            "id": ticket.id,
            "order_id": order.id,
            "order_number": order.order_number,
            "order_type": order.order_type,
            "branch_id": branch.id,
            "branch_name": branch.name,
            "table_number": table.table_number if table is not None else None,
            "station_id": ticket.station_id,
            "station_name_lo": station.name_lo if station is not None else None,
            "station_name_en": station.name_en if station is not None else None,
            "submission_number": ticket.submission_number,
            "status": ticket.status,
            "submitted_at": ticket.created_at,
            "elapsed_seconds": elapsed,
            "items": [
                KitchenTicketItemDisplayOut.model_validate(
                    {
                        "id": item.id,
                        "order_item_id": item.order_item_id,
                        "action": item.action,
                        "status": item.status,
                        "action_reason": item.action_reason,
                        "name_lo_snapshot": item.name_lo_snapshot,
                        "name_en_snapshot": item.name_en_snapshot,
                        "quantity": item.quantity,
                        "notes": item.notes,
                        "created_at": item.created_at,
                        "modifiers": [
                            KitchenTicketModifierOut.model_validate(modifier)
                            for modifier in item.order_item.modifiers
                        ],
                        "status_history": histories_by_item.get(item.id, []),
                    }
                )
                for item in ticket_items
            ],
            "status_history": ticket_histories,
        }
    )


def ensure_ticket_access(
    db: Session, user: User, ticket_id: uuid.UUID, *, lock: bool = False
) -> tuple[KitchenTicket, RestaurantOrder, Branch]:
    query = (
        select(KitchenTicket, RestaurantOrder, Branch)
        .join(RestaurantOrder, RestaurantOrder.id == KitchenTicket.order_id)
        .join(Branch, Branch.id == RestaurantOrder.branch_id)
        .where(KitchenTicket.id == ticket_id, Branch.restaurant_id == user.restaurant_id)
    )
    if lock:
        query = query.with_for_update(of=KitchenTicket)
    row = db.execute(query).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kitchen ticket not found")
    ticket, order, branch = row
    ensure_station_access(db, user, branch.id, ticket.station_id)
    return ticket, order, branch


@router.get("/branches", response_model=list[KitchenBranchOut])
def list_kitchen_branches(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_access),
):
    allowed_branch_ids = {item.branch_id for item in current_user.user_branches}
    query = select(Branch).where(Branch.restaurant_id == current_user.restaurant_id, Branch.is_active.is_(True))
    if allowed_branch_ids:
        query = query.where(Branch.id.in_(allowed_branch_ids))
    return db.scalars(query.order_by(Branch.name)).all()


@router.get("/context", response_model=KitchenContextOut)
def kitchen_context(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_access),
):
    allowed_branch_ids = {item.branch_id for item in current_user.user_branches}
    query = select(Branch).where(Branch.restaurant_id == current_user.restaurant_id, Branch.is_active.is_(True))
    if allowed_branch_ids:
        query = query.where(Branch.id.in_(allowed_branch_ids))
    return {
        "branches": db.scalars(query.order_by(Branch.name)).all(),
        "can_manage": has_kitchen_management(current_user, db),
    }


@router.patch("/branches/{branch_id}/settings", response_model=KitchenBranchOut)
def update_kitchen_branch_settings(
    branch_id: uuid.UUID,
    payload: KitchenBranchSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_management),
):
    branch = ensure_branch_access(db, current_user, branch_id)
    branch.kitchen_delay_threshold_minutes = payload.delay_threshold_minutes
    add_audit(
        db,
        current_user,
        "kitchen.branch_settings.updated",
        "branch",
        branch.id,
        {"delay_threshold_minutes": payload.delay_threshold_minutes},
    )
    db.commit()
    db.refresh(branch)
    return branch


@router.get("/branches/{branch_id}/staff", response_model=list[KitchenStationUserOut])
def list_branch_staff(
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_management),
):
    ensure_branch_access(db, current_user, branch_id)
    return db.scalars(
        select(User)
        .join(UserBranch, UserBranch.user_id == User.id)
        .where(UserBranch.branch_id == branch_id, User.is_active.is_(True))
        .order_by(User.full_name)
    ).all()


@router.get("/branches/{branch_id}/routing-options", response_model=KitchenStationRoutingOut)
def list_kitchen_routing_options(
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_management),
):
    ensure_branch_access(db, current_user, branch_id)
    categories = db.scalars(
        select(MenuCategory)
        .where(
            MenuCategory.restaurant_id == current_user.restaurant_id,
            MenuCategory.is_active.is_(True),
        )
        .order_by(MenuCategory.name_lo)
    ).all()
    items = db.scalars(
        select(MenuItem)
        .where(
            MenuItem.restaurant_id == current_user.restaurant_id,
            MenuItem.is_active.is_(True),
        )
        .order_by(MenuItem.name_lo)
    ).all()
    return {
        "categories": categories,
        "menu_items": items,
    }


@router.get("/stations", response_model=list[KitchenStationOut])
def list_kitchen_stations(
    branch_id: uuid.UUID,
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_access),
):
    ensure_branch_access(db, current_user, branch_id)
    query = select(KitchenStation).where(KitchenStation.branch_id == branch_id)
    if not include_inactive:
        query = query.where(KitchenStation.is_active.is_(True))
    if not has_kitchen_management(current_user, db):
        station_ids = assigned_station_ids(db, current_user, branch_id)
        query = query.where(KitchenStation.id.in_(station_ids))
    return db.scalars(query.order_by(KitchenStation.name_en)).all()


@router.post("/stations", response_model=KitchenStationOut, status_code=status.HTTP_201_CREATED)
def create_kitchen_station(
    payload: KitchenStationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_management),
):
    ensure_branch_access(db, current_user, payload.branch_id)
    station = KitchenStation(
        id=uuid.uuid4(),
        branch_id=payload.branch_id,
        name_lo=payload.name_lo,
        name_en=payload.name_en,
    )
    db.add(station)
    add_audit(db, current_user, "kitchen.station.created", "kitchen_station", station.id, {})
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Kitchen station already exists") from exc
    db.refresh(station)
    return station


@router.patch("/stations/{station_id}", response_model=KitchenStationOut)
def update_kitchen_station(
    station_id: uuid.UUID,
    payload: KitchenStationUpdate,
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_management),
):
    ensure_branch_access(db, current_user, branch_id)
    station = db.scalar(
        select(KitchenStation).where(
            KitchenStation.id == station_id,
            KitchenStation.branch_id == branch_id,
        )
    )
    if station is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kitchen station not found")
    for field in payload.model_fields_set:
        setattr(station, field, getattr(payload, field))
    add_audit(db, current_user, "kitchen.station.updated", "kitchen_station", station.id, payload.model_dump())
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Kitchen station name already exists") from exc
    db.refresh(station)
    return station


@router.get("/stations/{station_id}/users", response_model=list[KitchenStationUserOut])
def list_station_users(
    station_id: uuid.UUID,
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_management),
):
    ensure_station_access(db, current_user, branch_id, station_id, manager=True)
    return db.scalars(
        select(User)
        .join(KitchenStationUser, KitchenStationUser.user_id == User.id)
        .where(
            KitchenStationUser.station_id == station_id,
            KitchenStationUser.branch_id == branch_id,
            User.is_active.is_(True),
        )
        .order_by(User.full_name)
    ).all()


@router.get("/stations/{station_id}/routing", response_model=KitchenStationRoutingOut)
def get_station_routing(
    station_id: uuid.UUID,
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_management),
):
    ensure_station_access(db, current_user, branch_id, station_id, manager=True)
    categories = db.execute(
        select(MenuCategory.id, MenuCategory.name_lo, MenuCategory.name_en)
        .join(
            MenuCategoryKitchenStation,
            MenuCategoryKitchenStation.category_id == MenuCategory.id,
        )
        .where(
            MenuCategoryKitchenStation.branch_id == branch_id,
            MenuCategoryKitchenStation.station_id == station_id,
        )
        .order_by(MenuCategory.name_lo)
    ).all()
    items = db.execute(
        select(MenuItem.id, MenuItem.name_lo, MenuItem.name_en)
        .join(MenuItemKitchenStation, MenuItemKitchenStation.menu_item_id == MenuItem.id)
        .where(
            MenuItemKitchenStation.branch_id == branch_id,
            MenuItemKitchenStation.station_id == station_id,
        )
        .order_by(MenuItem.name_lo)
    ).all()
    return {
        "categories": [{"id": row.id, "name_lo": row.name_lo, "name_en": row.name_en} for row in categories],
        "menu_items": [{"id": row.id, "name_lo": row.name_lo, "name_en": row.name_en} for row in items],
    }


@router.put("/stations/{station_id}/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def assign_station_user(
    station_id: uuid.UUID,
    user_id: uuid.UUID,
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_management),
):
    ensure_station_access(db, current_user, branch_id, station_id, manager=True)
    user = db.scalar(
        select(User)
        .join(UserBranch, UserBranch.user_id == User.id)
        .where(
            User.id == user_id,
            User.restaurant_id == current_user.restaurant_id,
            UserBranch.branch_id == branch_id,
            User.is_active.is_(True),
        )
    )
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch staff member not found")
    if db.get(KitchenStationUser, (station_id, user_id)) is None:
        db.add(KitchenStationUser(station_id=station_id, user_id=user_id, branch_id=branch_id))
    add_audit(
        db,
        current_user,
        "kitchen.station_user.assigned",
        "kitchen_station",
        station_id,
        {"user_id": str(user_id), "branch_id": str(branch_id)},
    )
    db.commit()
    return None


@router.delete("/stations/{station_id}/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_station_user(
    station_id: uuid.UUID,
    user_id: uuid.UUID,
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_management),
):
    ensure_station_access(db, current_user, branch_id, station_id, manager=True)
    assignment = db.get(KitchenStationUser, (station_id, user_id))
    if assignment is not None and assignment.branch_id == branch_id:
        db.delete(assignment)
        add_audit(
            db,
            current_user,
            "kitchen.station_user.removed",
            "kitchen_station",
            station_id,
            {"user_id": str(user_id), "branch_id": str(branch_id)},
        )
        db.commit()
    return None


@router.put("/stations/{station_id}/menu-items/{menu_item_id}", response_model=KitchenStationOut)
def assign_station_menu_item(
    station_id: uuid.UUID,
    menu_item_id: uuid.UUID,
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_management),
):
    station = ensure_station_access(db, current_user, branch_id, station_id, manager=True)
    if station is None or not station.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kitchen station not found")
    item = db.scalar(
        select(MenuItem).where(
            MenuItem.id == menu_item_id,
            MenuItem.restaurant_id == current_user.restaurant_id,
        )
    )
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Menu item not found")
    mapping = db.get(MenuItemKitchenStation, (menu_item_id, branch_id))
    if mapping is None:
        mapping = MenuItemKitchenStation(menu_item_id=menu_item_id, branch_id=branch_id, station_id=station_id)
        db.add(mapping)
    else:
        mapping.station_id = station_id
    add_audit(
        db,
        current_user,
        "kitchen.menu_item_station.assigned",
        "menu_item",
        menu_item_id,
        {"branch_id": str(branch_id), "station_id": str(station_id)},
    )
    db.commit()
    return station


@router.delete("/stations/{station_id}/menu-items/{menu_item_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_station_menu_item(
    station_id: uuid.UUID,
    menu_item_id: uuid.UUID,
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_management),
):
    ensure_station_access(db, current_user, branch_id, station_id, manager=True)
    mapping = db.get(MenuItemKitchenStation, (menu_item_id, branch_id))
    if mapping is not None and mapping.station_id == station_id:
        db.delete(mapping)
        add_audit(
            db,
            current_user,
            "kitchen.menu_item_station.removed",
            "menu_item",
            menu_item_id,
            {"branch_id": str(branch_id), "station_id": str(station_id)},
        )
        db.commit()
    return None


@router.put("/stations/{station_id}/categories/{category_id}", response_model=KitchenStationOut)
def assign_station_category(
    station_id: uuid.UUID,
    category_id: uuid.UUID,
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_management),
):
    station = ensure_station_access(db, current_user, branch_id, station_id, manager=True)
    if station is None or not station.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kitchen station not found")
    category = db.scalar(
        select(MenuCategory).where(
            MenuCategory.id == category_id,
            MenuCategory.restaurant_id == current_user.restaurant_id,
        )
    )
    if category is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Menu category not found")
    mapping = db.get(MenuCategoryKitchenStation, (category_id, branch_id))
    if mapping is None:
        db.add(MenuCategoryKitchenStation(category_id=category_id, branch_id=branch_id, station_id=station_id))
    else:
        mapping.station_id = station_id
    add_audit(
        db,
        current_user,
        "kitchen.category_station.assigned",
        "menu_category",
        category_id,
        {"branch_id": str(branch_id), "station_id": str(station_id)},
    )
    db.commit()
    return station


@router.delete("/stations/{station_id}/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_station_category(
    station_id: uuid.UUID,
    category_id: uuid.UUID,
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_management),
):
    ensure_station_access(db, current_user, branch_id, station_id, manager=True)
    mapping = db.get(MenuCategoryKitchenStation, (category_id, branch_id))
    if mapping is not None and mapping.station_id == station_id:
        db.delete(mapping)
        add_audit(
            db,
            current_user,
            "kitchen.category_station.removed",
            "menu_category",
            category_id,
            {"branch_id": str(branch_id), "station_id": str(station_id)},
        )
        db.commit()
    return None


@router.get("/tickets", response_model=list[KitchenTicketDisplayOut])
def list_kitchen_tickets(
    branch_id: uuid.UUID,
    station_id: uuid.UUID | None = None,
    ticket_status: KitchenStatus | None = Query(default=None, alias="status"),
    include_closed: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_access),
):
    ensure_branch_access(db, current_user, branch_id)
    manager = has_kitchen_management(current_user, db)
    query = ticket_rows_query().where(Branch.id == branch_id)
    if station_id is not None:
        ensure_station_access(db, current_user, branch_id, station_id)
        query = query.where(KitchenTicket.station_id == station_id)
    elif not manager:
        station_ids = assigned_station_ids(db, current_user, branch_id)
        query = query.where(KitchenTicket.station_id.in_(station_ids))
    if ticket_status is not None:
        query = query.where(KitchenTicket.status == ticket_status.value)
    elif not include_closed:
        cancelled_recently = and_(
            KitchenTicket.status == "cancelled",
            KitchenTicket.created_at >= datetime.now(timezone.utc) - timedelta(hours=1),
        )
        query = query.where(KitchenTicket.status != "served", or_(KitchenTicket.status != "cancelled", cancelled_recently))
    rows = db.execute(
        query.order_by(KitchenTicket.created_at, KitchenTicket.submission_number)
    ).all()
    return [ticket_output(db, row[0].id) for row in rows]


def apply_ticket_status(
    db: Session,
    ticket: KitchenTicket,
    order: RestaurantOrder,
    user: User,
    next_status: str,
    reason: str | None,
) -> None:
    if ticket.status == next_status:
        return
    if next_status not in KITCHEN_TRANSITIONS[ticket.status]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot change ticket status from {ticket.status} to {next_status}",
        )
    items = db.scalars(
        select(KitchenTicketItem)
        .where(KitchenTicketItem.ticket_id == ticket.id)
        .with_for_update()
    ).all()
    active_items = [item for item in items if item.action == "add"]
    for item in active_items:
        if item.status == next_status:
            continue
        if next_status not in KITCHEN_TRANSITIONS[item.status]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Ticket cannot move to {next_status} while an item is {item.status}",
            )
    for item in active_items:
        changed = record_item_status(db, item, next_status, user.id, reason)
        if changed and next_status == "ready":
            notify_order_viewers(
                db,
                branch_id=order.branch_id,
                kind="item_ready",
                dedupe_key=f"item-ready:{item.id}",
                message=f"{item.name_lo_snapshot} is ready",
                details={"order_number": order.order_number, "item_name": item.name_lo_snapshot},
                order_id=order.id,
                ticket_id=ticket.id,
                ticket_item_id=item.id,
            )
    changed = record_ticket_status(db, ticket, next_status, user.id, reason)
    if changed:
        if next_status == "ready":
            notify_order_viewers(
                db,
                branch_id=order.branch_id,
                kind="ticket_ready",
                dedupe_key=f"ticket-ready:{ticket.id}",
                message=f"Order {order.order_number} is ready at the kitchen station",
                details={"order_number": order.order_number},
                order_id=order.id,
                ticket_id=ticket.id,
            )
        elif next_status == "cancelled":
            notify_order_viewers(
                db,
                branch_id=order.branch_id,
                kind="attention",
                dedupe_key=f"ticket-cancelled:{ticket.id}",
                message=f"Kitchen ticket for order {order.order_number} was cancelled",
                details={"order_number": order.order_number, "reason": reason},
                order_id=order.id,
                ticket_id=ticket.id,
            )


@router.put("/tickets/{ticket_id}/status", response_model=KitchenTicketDisplayOut)
def update_ticket_status(
    ticket_id: uuid.UUID,
    payload: KitchenStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_access),
):
    ticket, order, branch = ensure_ticket_access(db, current_user, ticket_id, lock=True)
    previous_status = ticket.status
    apply_ticket_status(db, ticket, order, current_user, payload.status.value, payload.reason)
    if ticket.status == previous_status:
        return ticket_output(db, ticket.id)
    add_audit(
        db,
        current_user,
        "kitchen.ticket.status_changed",
        "kitchen_ticket",
        ticket.id,
        {"from_status": previous_status, "to_status": ticket.status, "reason": payload.reason},
    )
    record_kitchen_event(
        db,
        branch.id,
        ticket.station_id,
        "ticket.updated",
        {"ticket_id": str(ticket.id), "order_id": str(order.id), "status": ticket.status},
    )
    db.flush()
    order_status = update_order_progress(db, order.id, current_user.id)
    if order_status == "ready":
        record_kitchen_event(
            db,
            branch.id,
            ticket.station_id,
            "order.ready",
            {"ticket_id": str(ticket.id), "order_id": str(order.id), "order_number": order.order_number},
        )
    db.commit()
    return ticket_output(db, ticket.id)


@router.put("/tickets/{ticket_id}/items/{item_id}/status", response_model=KitchenTicketDisplayOut)
def update_kitchen_item_status(
    ticket_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: KitchenStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen_access),
):
    ticket, order, branch = ensure_ticket_access(db, current_user, ticket_id, lock=True)
    item = db.scalar(
        select(KitchenTicketItem)
        .where(
            KitchenTicketItem.id == item_id,
            KitchenTicketItem.ticket_id == ticket.id,
        )
        .with_for_update()
    )
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kitchen ticket item not found")
    if item.action != "add":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Voided items cannot be updated")
    next_status = payload.status.value
    previous_item_status = item.status
    if next_status != item.status:
        if next_status not in KITCHEN_TRANSITIONS[item.status]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot change item status from {item.status} to {next_status}",
            )
        record_item_status(db, item, next_status, current_user.id, payload.reason)
        items = db.scalars(
            select(KitchenTicketItem).where(KitchenTicketItem.ticket_id == ticket.id)
        ).all()
        derived_status = status_after_item_change(ticket.status, items)
        ticket_changed = record_ticket_status(
            db,
            ticket,
            derived_status,
            current_user.id,
            "Derived from item status update",
        )
        if next_status == "ready":
            notify_order_viewers(
                db,
                branch_id=order.branch_id,
                kind="item_ready",
                dedupe_key=f"item-ready:{item.id}",
                message=f"{item.name_lo_snapshot} is ready",
                details={"order_number": order.order_number, "item_name": item.name_lo_snapshot},
                order_id=order.id,
                ticket_id=ticket.id,
                ticket_item_id=item.id,
            )
        elif next_status == "cancelled":
            notify_order_viewers(
                db,
                branch_id=order.branch_id,
                kind="attention",
                dedupe_key=f"item-cancelled:{item.id}",
                message=f"{item.name_lo_snapshot} on order {order.order_number} needs attention",
                details={"order_number": order.order_number, "reason": payload.reason},
                order_id=order.id,
                ticket_id=ticket.id,
                ticket_item_id=item.id,
            )
        if ticket_changed and derived_status == "ready":
            notify_order_viewers(
                db,
                branch_id=order.branch_id,
                kind="ticket_ready",
                dedupe_key=f"ticket-ready:{ticket.id}",
                message=f"Order {order.order_number} is ready at the kitchen station",
                details={"order_number": order.order_number},
                order_id=order.id,
                ticket_id=ticket.id,
            )
        elif ticket_changed and derived_status == "cancelled":
            notify_order_viewers(
                db,
                branch_id=order.branch_id,
                kind="attention",
                dedupe_key=f"ticket-cancelled:{ticket.id}",
                message=f"Kitchen ticket for order {order.order_number} was cancelled",
                details={"order_number": order.order_number, "reason": payload.reason},
                order_id=order.id,
                ticket_id=ticket.id,
            )
        add_audit(
            db,
            current_user,
            "kitchen.item.status_changed",
            "kitchen_ticket_item",
            item.id,
            {"from_status": previous_item_status, "to_status": next_status, "reason": payload.reason},
        )
        db.flush()
        order_status = update_order_progress(db, order.id, current_user.id)
        record_kitchen_event(
            db,
            branch.id,
            ticket.station_id,
            "ticket.updated",
            {
                "ticket_id": str(ticket.id),
                "order_id": str(order.id),
                "item_id": str(item.id),
                "item_status": item.status,
                "status": ticket.status,
            },
        )
        if order_status == "ready":
            record_kitchen_event(
                db,
                branch.id,
                ticket.station_id,
                "order.ready",
                {"ticket_id": str(ticket.id), "order_id": str(order.id), "order_number": order.order_number},
            )
        db.commit()
    return ticket_output(db, ticket.id)


def generate_delayed_notifications(db: Session, branch: Branch) -> None:
    threshold = datetime.now(timezone.utc) - timedelta(minutes=branch.kitchen_delay_threshold_minutes)
    delayed = db.execute(
        select(KitchenTicket, RestaurantOrder)
        .join(RestaurantOrder, RestaurantOrder.id == KitchenTicket.order_id)
        .where(
            RestaurantOrder.branch_id == branch.id,
            RestaurantOrder.status.in_(("sent_to_kitchen", "preparing")),
            KitchenTicket.status.in_(("pending", "acknowledged", "preparing")),
            KitchenTicket.created_at <= threshold,
        )
    ).all()
    for ticket, order in delayed:
        notify_order_viewers(
            db,
            branch_id=branch.id,
            kind="delayed",
            dedupe_key=f"delayed:{ticket.id}",
            message=f"Order {order.order_number} has been waiting in the kitchen",
            details={"order_number": order.order_number, "ticket_id": str(ticket.id)},
            order_id=order.id,
            ticket_id=ticket.id,
        )


@router.get("/notifications", response_model=list[KitchenNotificationOut])
def list_kitchen_notifications(
    branch_id: uuid.UUID | None = None,
    unread_only: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    permissions = get_user_permission_codes(current_user, db)
    if "orders.view" not in permissions and "orders.manage" not in permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Order viewing permission required")
    allowed_branch_ids = {item.branch_id for item in current_user.user_branches}
    branch_query = select(Branch).where(Branch.restaurant_id == current_user.restaurant_id, Branch.is_active.is_(True))
    if allowed_branch_ids:
        branch_query = branch_query.where(Branch.id.in_(allowed_branch_ids))
    if branch_id is not None:
        branch_query = branch_query.where(Branch.id == branch_id)
    branches = db.scalars(branch_query).all()
    if branch_id is not None and not branches:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    for branch in branches:
        generate_delayed_notifications(db, branch)
    query = select(KitchenNotification).where(KitchenNotification.user_id == current_user.id)
    if branch_id is not None:
        query = query.where(KitchenNotification.branch_id == branch_id)
    else:
        query = query.where(KitchenNotification.branch_id.in_([branch.id for branch in branches]))
    if unread_only:
        query = query.where(KitchenNotification.read_at.is_(None))
    return db.scalars(query.order_by(KitchenNotification.created_at.desc()).limit(100)).all()


@router.post("/notifications/{notification_id}/read", response_model=KitchenNotificationOut)
def mark_kitchen_notification_read(
    notification_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    permissions = get_user_permission_codes(current_user, db)
    if "orders.view" not in permissions and "orders.manage" not in permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Order viewing permission required")
    notification = db.scalar(
        select(KitchenNotification)
        .join(Branch, Branch.id == KitchenNotification.branch_id)
        .where(
            KitchenNotification.id == notification_id,
            KitchenNotification.user_id == current_user.id,
            Branch.restaurant_id == current_user.restaurant_id,
        )
        .with_for_update()
    )
    if notification is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kitchen notification not found")
    ensure_branch_access(db, current_user, notification.branch_id, active=False)
    if notification.read_at is None:
        notification.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(notification)
    return notification


def load_kitchen_events(
    branch_id: uuid.UUID,
    station_ids: set[uuid.UUID],
    cursor: int,
    manager: bool,
) -> list[dict]:
    with SessionLocal() as db:
        query = select(KitchenEvent).where(
            KitchenEvent.branch_id == branch_id,
            KitchenEvent.id > cursor,
        )
        if station_ids:
            query = query.where(KitchenEvent.station_id.in_(station_ids))
        elif not manager:
            return []
        events = db.scalars(query.order_by(KitchenEvent.id).limit(200)).all()
        return [
            {
                "id": event.id,
                "type": event.event_type,
                "station_id": str(event.station_id) if event.station_id else None,
                "payload": event.payload,
                "created_at": event.created_at.isoformat(),
            }
            for event in events
        ]


@router.websocket("/ws")
async def kitchen_websocket(
    websocket: WebSocket,
    branch_id: uuid.UUID,
    station_id: uuid.UUID | None = None,
):
    protocols = websocket.scope.get("subprotocols", [])
    if len(protocols) != 2 or protocols[0] != "bearer":
        await websocket.close(code=4401)
        return
    try:
        user_id = decode_access_token(protocols[1])
    except (jwt.InvalidTokenError, ValueError, KeyError):
        await websocket.close(code=4401)
        return

    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        if user is None or not user.is_active or not has_kitchen_access(user, db):
            await websocket.close(code=4403)
            return
        try:
            ensure_branch_access(db, user, branch_id)
            manager = has_kitchen_management(user, db)
            if station_id is not None:
                ensure_station_access(db, user, branch_id, station_id, manager=manager)
            elif not manager and not assigned_station_ids(db, user, branch_id):
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No kitchen stations assigned")
        except HTTPException as exc:
            await websocket.close(code=4404 if exc.status_code == 404 else 4403)
            return

        station_ids = assigned_station_ids(db, user, branch_id) if not manager else set()
        if station_id is not None:
            station_ids = {station_id}
        event_query = select(func.max(KitchenEvent.id)).where(KitchenEvent.branch_id == branch_id)
        if station_ids:
            event_query = event_query.where(KitchenEvent.station_id.in_(station_ids))
        elif station_id is None and not manager:
            await websocket.close(code=4403)
            return
        cursor = db.scalar(event_query) or 0
    finally:
        db.close()

    await websocket.accept(subprotocol="bearer")
    await websocket.send_json({"type": "connected", "last_event_id": cursor})
    try:
        while True:
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=0.5)
            except asyncio.TimeoutError:
                pass
            event_data = await asyncio.to_thread(
                load_kitchen_events,
                branch_id,
                station_ids,
                cursor,
                manager,
            )
            for event in event_data:
                try:
                    await websocket.send_json(event)
                except RuntimeError:
                    return
                cursor = event["id"]
    except WebSocketDisconnect:
        return
