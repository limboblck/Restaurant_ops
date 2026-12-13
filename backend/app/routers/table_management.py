import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.dependencies import get_user_permission_codes, require_permission
from app.models import (
    AuditLog,
    Branch,
    DiningArea,
    DiningTable,
    DiningTableSession,
    DiningTableSessionHistory,
    DiningTableStatusHistory,
    RestaurantOrder,
    User,
)
from app.services.table_sessions import open_table_session_record
from app.schemas import (
    DiningTableBranchSettingsUpdate,
    DiningTableCreate,
    DiningTableOut,
    DiningTableSessionHistoryOut,
    DiningTableSessionOpen,
    DiningTableSessionOut,
    DiningTableSessionMerge,
    DiningTableSessionTransfer,
    DiningTableStatus,
    DiningTableStatusHistoryOut,
    DiningTableStatusUpdate,
    DiningTableUpdate,
    TableAreaCreate,
    TableAreaOut,
    TableAreaUpdate,
    TableBranchOut,
    TableManagementContextOut,
)

router = APIRouter(prefix="/api", tags=["Table Management"])

ALLOWED_STATUS_TRANSITIONS = {
    DiningTableStatus.AVAILABLE: {DiningTableStatus.RESERVED, DiningTableStatus.CLEANING},
    DiningTableStatus.RESERVED: {DiningTableStatus.AVAILABLE},
    DiningTableStatus.CLEANING: {DiningTableStatus.AVAILABLE},
    DiningTableStatus.OCCUPIED: set(),
}


def audit(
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


def accessible_branch_ids(user: User) -> set[uuid.UUID]:
    return {assignment.branch_id for assignment in user.user_branches}


def ensure_branch_access(
    db: Session,
    user: User,
    branch_id: uuid.UUID,
    *,
    require_active: bool = False,
) -> Branch:
    branch = db.scalar(
        select(Branch).where(
            Branch.id == branch_id,
            Branch.restaurant_id == user.restaurant_id,
        )
    )
    allowed_ids = accessible_branch_ids(user)
    if branch is None or (allowed_ids and branch_id not in allowed_ids):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    if require_active and not branch.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Branch is inactive")
    return branch


def get_area(
    db: Session,
    area_id: uuid.UUID,
    user: User,
    *,
    branch_id: uuid.UUID | None = None,
) -> DiningArea:
    query = select(DiningArea).join(Branch).where(
        DiningArea.id == area_id,
        Branch.restaurant_id == user.restaurant_id,
    )
    if branch_id is not None:
        query = query.where(DiningArea.branch_id == branch_id)
    allowed_ids = accessible_branch_ids(user)
    if allowed_ids:
        query = query.where(DiningArea.branch_id.in_(allowed_ids))
    area = db.scalar(query)
    if area is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dining area not found")
    return area


def get_table(
    db: Session,
    table_id: uuid.UUID,
    user: User,
    *,
    lock: bool = False,
) -> DiningTable:
    query = (
        select(DiningTable)
        .join(Branch, DiningTable.branch_id == Branch.id)
        .options(selectinload(DiningTable.area))
        .where(
            DiningTable.id == table_id,
            Branch.restaurant_id == user.restaurant_id,
        )
    )
    allowed_ids = accessible_branch_ids(user)
    if allowed_ids:
        query = query.where(DiningTable.branch_id.in_(allowed_ids))
    if lock:
        query = query.with_for_update(of=DiningTable)
    table = db.scalar(query)
    if table is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Table not found")
    return table


def get_session(
    db: Session,
    session_id: uuid.UUID,
    user: User,
    *,
    lock: bool = False,
) -> DiningTableSession:
    query = (
        select(DiningTableSession)
        .join(DiningTable, DiningTableSession.table_id == DiningTable.id)
        .join(Branch, DiningTable.branch_id == Branch.id)
        .where(
            DiningTableSession.id == session_id,
            Branch.restaurant_id == user.restaurant_id,
        )
    )
    allowed_ids = accessible_branch_ids(user)
    if allowed_ids:
        query = query.where(DiningTable.branch_id.in_(allowed_ids))
    if lock:
        query = query.with_for_update(of=DiningTableSession)
    table_session = db.scalar(query)
    if table_session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Table session not found")
    return table_session


def add_status_history(
    db: Session,
    table: DiningTable,
    new_status: DiningTableStatus,
    user: User,
    *,
    reason: str | None = None,
    session_id: uuid.UUID | None = None,
) -> None:
    previous_status = table.status
    if previous_status == new_status.value:
        return
    table.status = new_status.value
    db.add(
        DiningTableStatusHistory(
            table_id=table.id,
            session_id=session_id,
            from_status=previous_status,
            to_status=new_status.value,
            reason=reason,
            changed_by=user.id,
        )
    )


def add_session_history(
    db: Session,
    table_session: DiningTableSession,
    action: str,
    user: User,
    *,
    from_table_id: uuid.UUID | None = None,
    to_table_id: uuid.UUID | None = None,
    details: dict | None = None,
) -> None:
    db.add(
        DiningTableSessionHistory(
            session_id=table_session.id,
            action=action,
            from_table_id=from_table_id,
            to_table_id=to_table_id,
            actor_id=user.id,
            details=details or {},
        )
    )


def commit_with_conflict(
    db: Session,
    constraint_names: set[str],
    detail: str,
) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint_name in constraint_names:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail) from exc
        raise


def session_out(
    table_session: DiningTableSession,
    active_order: dict | None = None,
) -> DiningTableSessionOut:
    return DiningTableSessionOut(
        id=table_session.id,
        table_id=table_session.table_id,
        customer_name=table_session.customer_name,
        customer_phone=table_session.customer_phone,
        party_size=table_session.party_size,
        opened_at=table_session.opened_at,
        closed_at=table_session.closed_at,
        active_order=active_order,
    )


def table_out(
    table: DiningTable,
    active_session: DiningTableSession | None = None,
    active_order: dict | None = None,
) -> DiningTableOut:
    return DiningTableOut(
        id=table.id,
        branch_id=table.branch_id,
        area_id=table.area_id,
        table_number=table.table_number,
        capacity=table.capacity,
        status=DiningTableStatus(table.status),
        is_active=table.is_active,
        area=TableAreaOut.model_validate(table.area),
        active_session=session_out(active_session, active_order) if active_session is not None else None,
        created_at=table.created_at,
        updated_at=table.updated_at,
    )


def load_table_outputs(db: Session, tables: list[DiningTable]) -> list[DiningTableOut]:
    if not tables:
        return []
    table_ids = [table.id for table in tables]
    sessions = db.scalars(
        select(DiningTableSession).where(
            DiningTableSession.table_id.in_(table_ids),
            DiningTableSession.closed_at.is_(None),
        )
    ).all()
    sessions_by_table = {item.table_id: item for item in sessions}
    session_ids = [item.id for item in sessions]
    active_orders = db.scalars(
        select(RestaurantOrder)
        .where(
            RestaurantOrder.table_session_id.in_(session_ids),
            RestaurantOrder.status.notin_(("completed", "cancelled")),
        )
        .order_by(RestaurantOrder.created_at.desc())
    ).all() if session_ids else []
    orders_by_session = {}
    for order in active_orders:
        orders_by_session.setdefault(
            order.table_session_id,
            {
                "id": order.id,
                "order_number": order.order_number,
                "status": order.status,
                "grand_total": order.grand_total,
            },
        )
    return [
        table_out(
            table,
            sessions_by_table.get(table.id),
            orders_by_session.get(sessions_by_table[table.id].id)
            if table.id in sessions_by_table
            else None,
        )
        for table in tables
    ]


@router.get("/tables/context", response_model=TableManagementContextOut)
def table_context(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.view")),
):
    permission_codes = get_user_permission_codes(current_user, db)
    return TableManagementContextOut(
        can_manage="tables.manage" in permission_codes,
        branch_scoped=bool(current_user.user_branches),
    )


@router.get("/tables/branches", response_model=list[TableBranchOut])
def list_table_branches(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.view")),
):
    query = select(Branch).where(
        Branch.restaurant_id == current_user.restaurant_id,
        Branch.is_active.is_(True),
    )
    allowed_ids = accessible_branch_ids(current_user)
    if allowed_ids:
        query = query.where(Branch.id.in_(allowed_ids))
    branches = db.scalars(query.order_by(Branch.name)).all()
    return [
        TableBranchOut(
            id=branch.id,
            name=branch.name,
            code=branch.code,
            cleaning_after_checkout=branch.cleaning_after_checkout,
        )
        for branch in branches
    ]


@router.patch("/tables/branches/{branch_id}/settings", response_model=TableBranchOut)
def update_table_branch_settings(
    branch_id: uuid.UUID,
    payload: DiningTableBranchSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.manage")),
):
    branch = ensure_branch_access(db, current_user, branch_id, require_active=True)
    branch.cleaning_after_checkout = payload.cleaning_after_checkout
    audit(db, current_user, "tables.branch_settings.updated", "branch", branch.id, {
        "cleaning_after_checkout": payload.cleaning_after_checkout,
    })
    db.commit()
    db.refresh(branch)
    return TableBranchOut(
        id=branch.id,
        name=branch.name,
        code=branch.code,
        cleaning_after_checkout=branch.cleaning_after_checkout,
    )


@router.get("/table-areas", response_model=list[TableAreaOut])
def list_table_areas(
    branch_id: uuid.UUID | None = None,
    include_inactive: bool = True,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.view")),
):
    query = (
        select(DiningArea)
        .join(Branch)
        .where(Branch.restaurant_id == current_user.restaurant_id)
    )
    if branch_id is not None:
        ensure_branch_access(db, current_user, branch_id)
        query = query.where(DiningArea.branch_id == branch_id)
    allowed_ids = accessible_branch_ids(current_user)
    if allowed_ids:
        query = query.where(DiningArea.branch_id.in_(allowed_ids))
    if not include_inactive:
        query = query.where(DiningArea.is_active.is_(True))
    return db.scalars(
        query.order_by(DiningArea.floor_name_en, DiningArea.sort_order, DiningArea.name_en)
    ).all()


@router.post(
    "/table-areas",
    response_model=TableAreaOut,
    status_code=status.HTTP_201_CREATED,
)
def create_table_area(
    payload: TableAreaCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.manage")),
):
    ensure_branch_access(db, current_user, payload.branch_id, require_active=True)
    area = DiningArea(id=uuid.uuid4(), **payload.model_dump())
    db.add(area)
    audit(db, current_user, "tables.area.created", "dining_area", area.id, payload.model_dump(mode="json"))
    commit_with_conflict(
        db,
        {"uq_dining_area_branch_floor_name"},
        "A dining area with this name already exists on the floor",
    )
    db.refresh(area)
    return area


@router.patch("/table-areas/{area_id}", response_model=TableAreaOut)
def update_table_area(
    area_id: uuid.UUID,
    payload: TableAreaUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.manage")),
):
    area = get_area(db, area_id, current_user)
    ensure_branch_access(db, current_user, area.branch_id, require_active=True)
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("is_active") is False:
        active_table_id = db.scalar(
            select(DiningTable.id).where(
                DiningTable.area_id == area.id,
                DiningTable.is_active.is_(True),
            ).limit(1)
        )
        if active_table_id is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Move or deactivate this area's tables before deactivating it",
            )
    for field, value in changes.items():
        setattr(area, field, value)
    audit(db, current_user, "tables.area.updated", "dining_area", area.id, payload.model_dump(mode="json", exclude_unset=True))
    commit_with_conflict(
        db,
        {"uq_dining_area_branch_floor_name"},
        "A dining area with this name already exists on the floor",
    )
    db.refresh(area)
    return area


@router.delete("/table-areas/{area_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_table_area(
    area_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.manage")),
):
    area = get_area(db, area_id, current_user)
    ensure_branch_access(db, current_user, area.branch_id, require_active=True)
    if db.scalar(select(DiningTable.id).where(DiningTable.area_id == area.id).limit(1)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Move or deactivate this area's tables before deleting it",
        )
    audit(db, current_user, "tables.area.deleted", "dining_area", area.id, {
        "name_en": area.name_en,
        "floor_name_en": area.floor_name_en,
    })
    db.delete(area)
    db.commit()


@router.get("/tables", response_model=list[DiningTableOut])
def list_dining_tables(
    branch_id: uuid.UUID | None = None,
    area_id: uuid.UUID | None = None,
    floor: str | None = Query(default=None, min_length=1, max_length=100),
    search: str | None = Query(default=None, min_length=1, max_length=50),
    table_status: DiningTableStatus | None = Query(default=None, alias="status"),
    include_inactive: bool = False,
    limit: int = Query(default=500, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.view")),
):
    query = (
        select(DiningTable)
        .join(Branch, DiningTable.branch_id == Branch.id)
        .options(selectinload(DiningTable.area))
        .where(Branch.restaurant_id == current_user.restaurant_id)
    )
    if branch_id is not None:
        ensure_branch_access(db, current_user, branch_id)
        query = query.where(DiningTable.branch_id == branch_id)
    allowed_ids = accessible_branch_ids(current_user)
    if allowed_ids:
        query = query.where(DiningTable.branch_id.in_(allowed_ids))
    if area_id is not None:
        area = get_area(db, area_id, current_user, branch_id=branch_id)
        query = query.where(DiningTable.area_id == area.id)
    if floor is not None:
        query = query.join(DiningArea, DiningTable.area_id == DiningArea.id).where(
            or_(DiningArea.floor_name_lo == floor, DiningArea.floor_name_en == floor)
        )
    if search:
        query = query.where(DiningTable.table_number.ilike(f"%{search.strip()}%"))
    if table_status is not None:
        query = query.where(DiningTable.status == table_status.value)
    if not include_inactive:
        query = query.where(DiningTable.is_active.is_(True))
    if floor is not None:
        query = query.order_by(DiningArea.sort_order, DiningTable.table_number)
    else:
        query = query.order_by(DiningTable.table_number)
    tables = db.scalars(query.limit(limit).offset(offset)).unique().all()
    return load_table_outputs(db, tables)


@router.get("/tables/{table_id}", response_model=DiningTableOut)
def get_dining_table(
    table_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.view")),
):
    table = get_table(db, table_id, current_user)
    return load_table_outputs(db, [table])[0]


@router.post("/tables", response_model=DiningTableOut, status_code=status.HTTP_201_CREATED)
def create_dining_table(
    payload: DiningTableCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.manage")),
):
    ensure_branch_access(db, current_user, payload.branch_id, require_active=True)
    area = get_area(db, payload.area_id, current_user, branch_id=payload.branch_id)
    if not area.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Dining area is inactive")
    table = DiningTable(id=uuid.uuid4(), **payload.model_dump())
    db.add(table)
    add_status_history(db, table, DiningTableStatus.AVAILABLE, current_user, reason="Table created")
    audit(db, current_user, "tables.table.created", "dining_table", table.id, payload.model_dump(mode="json"))
    commit_with_conflict(
        db,
        {"uq_dining_table_branch_number"},
        "A table with this number already exists in the branch",
    )
    db.refresh(table)
    return table_out(table)


@router.patch("/tables/{table_id}", response_model=DiningTableOut)
def update_dining_table(
    table_id: uuid.UUID,
    payload: DiningTableUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.manage")),
):
    table = get_table(db, table_id, current_user, lock=True)
    ensure_branch_access(db, current_user, table.branch_id, require_active=True)
    changes = payload.model_dump(exclude_unset=True)
    has_active_session = db.scalar(
        select(DiningTableSession.id).where(
            DiningTableSession.table_id == table.id,
            DiningTableSession.closed_at.is_(None),
        ).limit(1)
    ) is not None
    if has_active_session and {"table_number", "area_id", "capacity"} & changes.keys():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Close or transfer the active session before changing table details",
        )
    if changes.get("is_active") is False and (
        has_active_session or table.status != DiningTableStatus.AVAILABLE.value
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only available tables without active sessions can be deactivated",
        )
    if "area_id" in changes:
        area = get_area(db, changes["area_id"], current_user, branch_id=table.branch_id)
        if not area.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Dining area is inactive")
    for field, value in changes.items():
        setattr(table, field, value)
    audit(db, current_user, "tables.table.updated", "dining_table", table.id, payload.model_dump(mode="json", exclude_unset=True))
    commit_with_conflict(
        db,
        {"uq_dining_table_branch_number"},
        "A table with this number already exists in the branch",
    )
    db.refresh(table)
    return table_out(table)


@router.post("/tables/{table_id}/status", response_model=DiningTableOut)
def update_dining_table_status(
    table_id: uuid.UUID,
    payload: DiningTableStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.manage")),
):
    table = get_table(db, table_id, current_user, lock=True)
    ensure_branch_access(db, current_user, table.branch_id, require_active=True)
    current_status = DiningTableStatus(table.status)
    if payload.status == current_status:
        return table_out(table)
    if payload.status not in ALLOWED_STATUS_TRANSITIONS[current_status]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot change table status from {current_status.value} to {payload.status.value}",
        )
    add_status_history(
        db,
        table,
        payload.status,
        current_user,
        reason=payload.reason,
    )
    audit(db, current_user, "tables.table.status_changed", "dining_table", table.id, {
        "from_status": current_status.value,
        "to_status": payload.status.value,
        "reason": payload.reason,
    })
    db.commit()
    db.refresh(table)
    return table_out(table)


@router.post(
    "/tables/{table_id}/sessions",
    response_model=DiningTableSessionOut,
    status_code=status.HTTP_201_CREATED,
)
def open_dining_table_session(
    table_id: uuid.UUID,
    payload: DiningTableSessionOpen,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.manage")),
):
    table = get_table(db, table_id, current_user, lock=True)
    ensure_branch_access(db, current_user, table.branch_id, require_active=True)
    try:
        table_session = open_table_session_record(
            db,
            table,
            current_user,
            party_size=payload.party_size,
            customer_name=payload.customer_name,
            customer_phone=payload.customer_phone,
        )
        commit_with_conflict(
            db,
            {"uq_dining_table_sessions_active_table"},
            "Table already has an active session",
        )
    except IntegrityError as exc:
        db.rollback()
        constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint_name == "uq_dining_table_sessions_active_table":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Table already has an active session",
            ) from exc
        raise
    db.refresh(table_session)
    return session_out(table_session)


@router.post(
    "/table-sessions/{session_id}/transfer",
    response_model=DiningTableSessionOut,
)
def transfer_dining_table_session(
    session_id: uuid.UUID,
    payload: DiningTableSessionTransfer,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.manage")),
):
    table_session = get_session(db, session_id, current_user, lock=True)
    if table_session.closed_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Closed sessions cannot be transferred")
    if table_session.table_id == payload.target_table_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Session is already assigned to this table")

    table_ids = sorted((table_session.table_id, payload.target_table_id), key=str)
    query = (
        select(DiningTable)
        .join(Branch, DiningTable.branch_id == Branch.id)
        .options(selectinload(DiningTable.area))
        .where(
            DiningTable.id.in_(table_ids),
            Branch.restaurant_id == current_user.restaurant_id,
        )
        .order_by(DiningTable.id)
        .options(selectinload(DiningTable.area))
        .with_for_update(of=DiningTable)
    )
    allowed_ids = accessible_branch_ids(current_user)
    if allowed_ids:
        query = query.where(DiningTable.branch_id.in_(allowed_ids))
    tables = db.scalars(query).unique().all()
    if len(tables) != 2:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Table not found")
    table_map = {table.id: table for table in tables}
    source = table_map[table_session.table_id]
    target = table_map[payload.target_table_id]
    ensure_branch_access(db, current_user, source.branch_id, require_active=True)
    if source.status != DiningTableStatus.OCCUPIED.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Source table is not occupied")
    if target.branch_id != source.branch_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sessions can only move within the same branch")
    if not target.is_active or target.status != DiningTableStatus.AVAILABLE.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Target table is not available")

    target_session = db.scalar(
        select(DiningTableSession.id).where(
            DiningTableSession.table_id == target.id,
            DiningTableSession.closed_at.is_(None),
        ).limit(1)
    )
    if target_session is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Target table already has an active session")

    source.status = DiningTableStatus.AVAILABLE.value
    add_status_history(
        db,
        target,
        DiningTableStatus.OCCUPIED,
        current_user,
        reason="Table session transferred in",
        session_id=table_session.id,
    )
    db.add(
        DiningTableStatusHistory(
            table_id=source.id,
            session_id=table_session.id,
            from_status=DiningTableStatus.OCCUPIED.value,
            to_status=DiningTableStatus.AVAILABLE.value,
            reason="Table session transferred out",
            changed_by=current_user.id,
        )
    )
    previous_table_id = table_session.table_id
    table_session.table_id = target.id
    add_session_history(
        db,
        table_session,
        "transferred",
        current_user,
        from_table_id=previous_table_id,
        to_table_id=target.id,
    )
    audit(db, current_user, "tables.session.transferred", "dining_table_session", table_session.id, {
        "from_table_id": str(previous_table_id),
        "to_table_id": str(target.id),
    })
    commit_with_conflict(
        db,
        {"uq_dining_table_sessions_active_table"},
        "Target table already has an active session",
    )
    db.refresh(table_session)
    return session_out(table_session)


@router.post(
    "/table-sessions/{session_id}/merge",
    response_model=DiningTableSessionOut,
)
def merge_dining_table_sessions(
    session_id: uuid.UUID,
    payload: DiningTableSessionMerge,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.manage")),
):
    source = get_session(db, session_id, current_user, lock=True)
    target = get_session(db, payload.target_session_id, current_user, lock=True)
    if source.closed_at is not None or target.closed_at is not None:
        raise HTTPException(status_code=409, detail="Closed sessions cannot be merged")
    if source.id == target.id:
        raise HTTPException(status_code=409, detail="A session cannot be merged with itself")

    source_table = get_table(db, source.table_id, current_user, lock=True)
    target_table = get_table(db, target.table_id, current_user, lock=True)
    if source_table.branch_id != target_table.branch_id:
        raise HTTPException(status_code=400, detail="Sessions can only merge within the same branch")

    source_orders = db.scalars(
        select(RestaurantOrder)
        .where(
            RestaurantOrder.table_session_id == source.id,
            RestaurantOrder.status != "cancelled",
        )
        .with_for_update()
    ).all()
    for order in source_orders:
        order.table_session_id = target.id
        order.updated_by = current_user.id

    source.closed_at = datetime.now(timezone.utc)
    source.closed_by = current_user.id
    add_status_history(
        db,
        source_table,
        DiningTableStatus.AVAILABLE,
        current_user,
        reason="Session merged into another table",
        session_id=source.id,
    )
    add_status_history(
        db,
        target_table,
        DiningTableStatus.OCCUPIED,
        current_user,
        reason="Session merged from another table",
        session_id=target.id,
    )
    add_session_history(
        db,
        source,
        "merged",
        current_user,
        from_table_id=source_table.id,
        to_table_id=target_table.id,
        details={"target_session_id": str(target.id), "order_count": len(source_orders)},
    )
    add_session_history(
        db,
        target,
        "merged_in",
        current_user,
        from_table_id=source_table.id,
        to_table_id=target_table.id,
        details={"source_session_id": str(source.id), "order_count": len(source_orders)},
    )
    audit(
        db,
        current_user,
        "tables.session.merged",
        "dining_table_session",
        source.id,
        {
            "source_session_id": str(source.id),
            "target_session_id": str(target.id),
            "order_count": len(source_orders),
        },
    )
    db.commit()
    db.refresh(target)
    return session_out(target)


@router.post(
    "/table-sessions/{session_id}/close",
    response_model=DiningTableSessionOut,
)
def close_dining_table_session(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.manage")),
):
    table_session = get_session(db, session_id, current_user, lock=True)
    if table_session.closed_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Table session is already closed")
    table = get_table(db, table_session.table_id, current_user, lock=True)
    branch = ensure_branch_access(db, current_user, table.branch_id)
    if table.status != DiningTableStatus.OCCUPIED.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Active session table is not occupied")

    table_session.closed_at = datetime.now(timezone.utc)
    table_session.closed_by = current_user.id
    next_status = (
        DiningTableStatus.CLEANING
        if branch.cleaning_after_checkout
        else DiningTableStatus.AVAILABLE
    )
    add_status_history(
        db,
        table,
        next_status,
        current_user,
        reason="Table session closed",
        session_id=table_session.id,
    )
    add_session_history(
        db,
        table_session,
        "closed",
        current_user,
        from_table_id=table.id,
        details={"table_status": next_status.value},
    )
    audit(db, current_user, "tables.session.closed", "dining_table_session", table_session.id, {
        "table_id": str(table.id),
        "table_status": next_status.value,
    })
    db.commit()
    db.refresh(table_session)
    return session_out(table_session)


@router.get(
    "/tables/{table_id}/status-history",
    response_model=list[DiningTableStatusHistoryOut],
)
def get_dining_table_status_history(
    table_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.view")),
):
    table = get_table(db, table_id, current_user)
    return db.scalars(
        select(DiningTableStatusHistory)
        .where(DiningTableStatusHistory.table_id == table.id)
        .order_by(DiningTableStatusHistory.created_at.desc())
        .limit(limit)
    ).all()


@router.get(
    "/table-sessions/{session_id}/history",
    response_model=list[DiningTableSessionHistoryOut],
)
def get_dining_table_session_history(
    session_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tables.view")),
):
    table_session = get_session(db, session_id, current_user)
    return db.scalars(
        select(DiningTableSessionHistory)
        .where(DiningTableSessionHistory.session_id == table_session.id)
        .order_by(DiningTableSessionHistory.created_at.desc())
        .limit(limit)
    ).all()
