import uuid
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    select,
)
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.types import Uuid

from app.database import Base, engine, get_db
from app.dependencies import get_current_user
from app.models import Branch, TimestampMixin, User


class InventoryItem(Base, TimestampMixin):
    __tablename__ = "inventory_items"
    __table_args__ = (
        UniqueConstraint("branch_id", "sku", name="uq_inventory_branch_sku"),
        CheckConstraint("current_stock >= 0", name="ck_inventory_stock_nonnegative"),
        CheckConstraint("reorder_level >= 0", name="ck_inventory_reorder_nonnegative"),
        CheckConstraint("unit_cost >= 0", name="ck_inventory_cost_nonnegative"),
        Index("ix_inventory_items_branch_active", "branch_id", "is_active"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sku: Mapped[str] = mapped_column(String(50), nullable=False)
    name_lo: Mapped[str] = mapped_column(String(200), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(100), default="ທົ່ວໄປ", nullable=False)
    unit: Mapped[str] = mapped_column(String(30), default="ກິໂລ", nullable=False)
    current_stock: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("0"), nullable=False)
    reorder_level: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("5"), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"
    __table_args__ = (
        CheckConstraint(
            "movement_type IN ('stock_in', 'stock_out', 'waste', 'adjustment')",
            name="ck_inventory_movement_type",
        ),
        Index("ix_inventory_movements_item_created", "item_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("inventory_items.id", ondelete="CASCADE"), nullable=False
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    movement_type: Mapped[str] = mapped_column(String(20), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    balance_before: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    balance_after: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    reason: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


Base.metadata.create_all(
    bind=engine,
    tables=[InventoryItem.__table__, InventoryMovement.__table__],
)


class InventoryItemCreate(BaseModel):
    branch_id: uuid.UUID
    sku: str = Field(..., min_length=1, max_length=50)
    name_lo: str = Field(..., min_length=1, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    category: str = Field(default="ທົ່ວໄປ", max_length=100)
    unit: str = Field(default="ກິໂລ", max_length=30)
    current_stock: Decimal = Field(default=Decimal("0"), ge=0)
    reorder_level: Decimal = Field(default=Decimal("5"), ge=0)
    unit_cost: Decimal = Field(default=Decimal("0"), ge=0)
    notes: str | None = None


class InventoryItemUpdate(BaseModel):
    sku: str | None = Field(default=None, min_length=1, max_length=50)
    name_lo: str | None = Field(default=None, min_length=1, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=100)
    unit: str | None = Field(default=None, max_length=30)
    reorder_level: Decimal | None = Field(default=None, ge=0)
    unit_cost: Decimal | None = Field(default=None, ge=0)
    notes: str | None = None
    is_active: bool | None = None


class StockAdjustRequest(BaseModel):
    movement_type: str = Field(..., pattern="^(stock_in|stock_out|waste|adjustment)$")
    quantity: Decimal = Field(..., ge=0)
    unit_cost: Decimal | None = Field(default=None, ge=0)
    reason: str | None = Field(default=None, max_length=300)


class InventoryItemOut(BaseModel):
    id: uuid.UUID
    restaurant_id: uuid.UUID
    branch_id: uuid.UUID
    sku: str
    name_lo: str
    name_en: str | None
    category: str
    unit: str
    current_stock: Decimal
    reorder_level: Decimal
    unit_cost: Decimal
    stock_value: Decimal
    is_low_stock: bool
    is_out_of_stock: bool
    notes: str | None
    is_active: bool


class InventoryMovementOut(BaseModel):
    id: uuid.UUID
    item_id: uuid.UUID
    movement_type: str
    quantity_delta: Decimal
    balance_before: Decimal
    balance_after: Decimal
    unit_cost: Decimal | None
    reason: str | None
    created_by_name: str
    created_at: datetime


router = APIRouter(prefix="/api/inventory", tags=["Inventory"])


def _check_branch_access(db: Session, current_user: User, branch_id: uuid.UUID) -> Branch:
    branch = db.get(Branch, branch_id)
    if branch is None or branch.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ບໍ່ພົບຂໍ້ມູນສາຂາ")
    if current_user.user_branches and branch_id not in {b.branch_id for b in current_user.user_branches}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="ບໍ່ມີສິດເຂົ້າເຖິງສາຂານີ້")
    return branch


def _serialize_item(item: InventoryItem) -> InventoryItemOut:
    stock = Decimal(str(item.current_stock))
    reorder = Decimal(str(item.reorder_level))
    cost = Decimal(str(item.unit_cost))
    return InventoryItemOut(
        id=item.id,
        restaurant_id=item.restaurant_id,
        branch_id=item.branch_id,
        sku=item.sku,
        name_lo=item.name_lo,
        name_en=item.name_en,
        category=item.category,
        unit=item.unit,
        current_stock=stock,
        reorder_level=reorder,
        unit_cost=cost,
        stock_value=(stock * cost).quantize(Decimal("0.01")),
        is_out_of_stock=stock <= 0,
        is_low_stock=stock <= reorder,
        notes=item.notes,
        is_active=item.is_active,
    )


@router.get("", response_model=list[InventoryItemOut])
def list_inventory_items(
    branch_id: uuid.UUID = Query(...),
    q: str | None = Query(default=None),
    low_stock_only: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_branch_access(db, current_user, branch_id)
    stmt = select(InventoryItem).where(
        InventoryItem.restaurant_id == current_user.restaurant_id,
        InventoryItem.branch_id == branch_id,
    )
    if low_stock_only:
        stmt = stmt.where(
            InventoryItem.is_active.is_(True),
            InventoryItem.current_stock <= InventoryItem.reorder_level,
        )
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            (InventoryItem.name_lo.ilike(like))
            | (InventoryItem.name_en.ilike(like))
            | (InventoryItem.sku.ilike(like))
            | (InventoryItem.category.ilike(like))
        )
    items = db.scalars(stmt.order_by(InventoryItem.name_lo)).all()
    return [_serialize_item(item) for item in items]


@router.post("", response_model=InventoryItemOut, status_code=status.HTTP_201_CREATED)
def create_inventory_item(
    payload: InventoryItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_branch_access(db, current_user, payload.branch_id)
    clean_sku = payload.sku.strip().upper()
    dup = db.scalar(
        select(InventoryItem).where(
            InventoryItem.branch_id == payload.branch_id,
            InventoryItem.sku == clean_sku,
        )
    )
    if dup:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"ລະຫັດວັດຖຸດິບ (SKU) '{clean_sku}' ມີໃນສາຂານີ້ແລ້ວ",
        )

    item = InventoryItem(
        restaurant_id=current_user.restaurant_id,
        branch_id=payload.branch_id,
        sku=clean_sku,
        name_lo=payload.name_lo.strip(),
        name_en=payload.name_en.strip() if payload.name_en and payload.name_en.strip() else None,
        category=payload.category.strip() or "ທົ່ວໄປ",
        unit=payload.unit.strip() or "ກິໂລ",
        current_stock=payload.current_stock,
        reorder_level=payload.reorder_level,
        unit_cost=payload.unit_cost,
        notes=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
    )
    db.add(item)
    db.flush()

    if payload.current_stock > 0:
        db.add(
            InventoryMovement(
                item_id=item.id,
                branch_id=item.branch_id,
                movement_type="stock_in",
                quantity_delta=payload.current_stock,
                balance_before=Decimal("0"),
                balance_after=payload.current_stock,
                unit_cost=payload.unit_cost,
                reason="ຍອດຍົກມາເລີ່ມຕົ້ນ (Initial Stock)",
                created_by=current_user.id,
            )
        )

    db.commit()
    db.refresh(item)
    return _serialize_item(item)


@router.patch("/{item_id}", response_model=InventoryItemOut)
def update_inventory_item(
    item_id: uuid.UUID,
    payload: InventoryItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = db.get(InventoryItem, item_id)
    if item is None or item.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ບໍ່ພົບລາຍການວັດຖຸດິບ")
    _check_branch_access(db, current_user, item.branch_id)

    updates = payload.model_dump(exclude_unset=True)
    if "sku" in updates and updates["sku"]:
        clean_sku = updates["sku"].strip().upper()
        dup = db.scalar(
            select(InventoryItem).where(
                InventoryItem.branch_id == item.branch_id,
                InventoryItem.sku == clean_sku,
                InventoryItem.id != item.id,
            )
        )
        if dup:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"ລະຫັດວັດຖຸດິບ (SKU) '{clean_sku}' ມີໃນສາຂານີ້ແລ້ວ",
            )
        updates["sku"] = clean_sku

    if "name_lo" in updates and updates["name_lo"]:
        updates["name_lo"] = updates["name_lo"].strip()
    if "name_en" in updates:
        updates["name_en"] = updates["name_en"].strip() if updates["name_en"] and updates["name_en"].strip() else None
    if "notes" in updates:
        updates["notes"] = updates["notes"].strip() if updates["notes"] and updates["notes"].strip() else None

    for key, value in updates.items():
        setattr(item, key, value)

    db.commit()
    db.refresh(item)
    return _serialize_item(item)


@router.post("/{item_id}/adjust", response_model=InventoryItemOut)
def adjust_inventory_stock(
    item_id: uuid.UUID,
    payload: StockAdjustRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = db.get(InventoryItem, item_id)
    if item is None or item.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ບໍ່ພົບລາຍການວັດຖຸດິບ")
    _check_branch_access(db, current_user, item.branch_id)

    before = Decimal(str(item.current_stock))
    qty = Decimal(str(payload.quantity))

    if payload.movement_type == "stock_in":
        if qty <= 0:
            raise HTTPException(status_code=400, detail="ຈຳນວນຮັບເຂົ້າຕ້ອງຫຼາຍກວ່າ 0")
        delta = qty
        after = before + qty
        if payload.unit_cost is not None:
            item.unit_cost = payload.unit_cost
    elif payload.movement_type in ("stock_out", "waste"):
        if qty <= 0:
            raise HTTPException(status_code=400, detail="ຈຳນວນເບີກອອກຕ້ອງຫຼາຍກວ່າ 0")
        if before < qty:
            raise HTTPException(
                status_code=400,
                detail=f"ສະຕັອກຄົງເຫຼືອບໍ່ພຽງພໍ (ມີຢູ່ {before} {item.unit})",
            )
        delta = -qty
        after = before - qty
    else:  # adjustment (set physical count)
        after = qty
        delta = after - before

    item.current_stock = after
    db.add(
        InventoryMovement(
            item_id=item.id,
            branch_id=item.branch_id,
            movement_type=payload.movement_type,
            quantity_delta=delta,
            balance_before=before,
            balance_after=after,
            unit_cost=payload.unit_cost if payload.unit_cost is not None else item.unit_cost,
            reason=payload.reason.strip() if payload.reason and payload.reason.strip() else None,
            created_by=current_user.id,
        )
    )

    db.commit()
    db.refresh(item)
    return _serialize_item(item)


@router.get("/{item_id}/movements", response_model=list[InventoryMovementOut])
def list_item_movements(
    item_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = db.get(InventoryItem, item_id)
    if item is None or item.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ບໍ່ພົບລາຍການວັດຖຸດິບ")
    _check_branch_access(db, current_user, item.branch_id)

    rows = db.execute(
        select(InventoryMovement, User.full_name)
        .join(User, User.id == InventoryMovement.created_by)
        .where(InventoryMovement.item_id == item.id)
        .order_by(InventoryMovement.created_at.desc())
        .limit(40)
    ).all()

    return [
        InventoryMovementOut(
            id=mv.id,
            item_id=mv.item_id,
            movement_type=mv.movement_type,
            quantity_delta=mv.quantity_delta,
            balance_before=mv.balance_before,
            balance_after=mv.balance_after,
            unit_cost=mv.unit_cost,
            reason=mv.reason,
            created_by_name=user_name,
            created_at=mv.created_at,
        )
        for mv, user_name in rows
    ]