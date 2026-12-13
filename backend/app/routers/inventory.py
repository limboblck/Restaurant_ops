import uuid
from datetime import datetime, timezone
from decimal import Decimal
import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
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
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.database import Base, get_db
from app.dependencies import get_current_user
from app.models import AuditLog, Branch, Ingredient, TimestampMixin, User


class InventoryItem(Base, TimestampMixin):
    __tablename__ = "inventory_items"
    __table_args__ = (
        UniqueConstraint("branch_id", "sku", name="uq_inventory_branch_sku"),
        UniqueConstraint("branch_id", "barcode", name="uq_inventory_branch_barcode"),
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
    barcode: Mapped[str | None] = mapped_column(String(100))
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
        UniqueConstraint("branch_id", "dedupe_key", name="uq_inventory_movements_branch_dedupe"),
        CheckConstraint(
            "movement_type IN ('stock_in', 'stock_out', 'waste', 'adjustment', 'stock_transfer_in', 'stock_transfer_out')",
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
    dedupe_key: Mapped[str | None] = mapped_column(String(150))
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class StockReservation(Base):
    __tablename__ = "stock_reservations"
    __table_args__ = (
        UniqueConstraint("order_item_id", "ingredient_id", name="uq_stock_reservations_order_item_ingredient"),
        CheckConstraint("quantity > 0", name="ck_stock_reservations_quantity_positive"),
        CheckConstraint("status IN ('reserved', 'released', 'consumed')", name="ck_stock_reservations_status"),
        Index("ix_stock_reservations_branch_status", "branch_id", "status"),
        Index("ix_stock_reservations_order_status", "order_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("order_items.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    ingredient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("ingredients.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    inventory_item_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("inventory_items.id", ondelete="SET NULL"), index=True
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="reserved", nullable=False)
    reserved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StockTransfer(Base, TimestampMixin):
    __tablename__ = "stock_transfers"
    __table_args__ = (
        CheckConstraint("source_branch_id <> destination_branch_id", name="ck_stock_transfers_distinct_branches"),
        CheckConstraint("status IN ('draft', 'in_transit', 'received', 'cancelled')", name="ck_stock_transfers_status"),
        Index("ix_stock_transfers_restaurant_created", "restaurant_id", "created_at"),
        Index("ix_stock_transfers_source_status", "source_branch_id", "status"),
        Index("ix_stock_transfers_destination_status", "destination_branch_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    destination_branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    dispatched_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    received_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    items: Mapped[list["StockTransferItem"]] = relationship(
        back_populates="transfer", cascade="all, delete-orphan"
    )


class StockTransferItem(Base):
    __tablename__ = "stock_transfer_items"
    __table_args__ = (
        UniqueConstraint("transfer_id", "source_inventory_item_id", name="uq_stock_transfer_items_transfer_source"),
        CheckConstraint("quantity > 0", name="ck_stock_transfer_items_quantity_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    transfer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stock_transfers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_inventory_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False
    )
    destination_inventory_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False
    )
    sku_snapshot: Mapped[str] = mapped_column(String(50), nullable=False)
    name_lo_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_snapshot: Mapped[str] = mapped_column(String(30), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    transfer: Mapped["StockTransfer"] = relationship(back_populates="items")


class InventoryItemCreate(BaseModel):
    branch_id: uuid.UUID
    sku: str = Field(..., min_length=1, max_length=50)
    barcode: str | None = Field(default=None, max_length=100)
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
    barcode: str | None = Field(default=None, max_length=100)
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
    barcode: str | None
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


class StockTransferItemCreate(BaseModel):
    source_inventory_item_id: uuid.UUID
    quantity: Decimal = Field(..., gt=0)


class StockTransferCreate(BaseModel):
    source_branch_id: uuid.UUID
    destination_branch_id: uuid.UUID
    note: str | None = Field(default=None, max_length=500)
    items: list[StockTransferItemCreate] = Field(..., min_length=1)


class StockTransferItemOut(BaseModel):
    source_inventory_item_id: uuid.UUID
    destination_inventory_item_id: uuid.UUID
    sku: str
    name_lo: str
    unit: str
    quantity: Decimal
    unit_cost: Decimal


class StockTransferOut(BaseModel):
    id: uuid.UUID
    source_branch_id: uuid.UUID
    destination_branch_id: uuid.UUID
    status: str
    note: str | None
    created_at: datetime
    dispatched_at: datetime | None
    received_at: datetime | None
    items: list[StockTransferItemOut]


class InventoryLookupOut(BaseModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    sku: str
    barcode: str | None
    name_lo: str
    name_en: str | None
    unit: str
    current_stock: Decimal
    unit_cost: Decimal
    is_active: bool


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
        barcode=item.barcode,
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


def _commit_inventory_item(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint_name in {"uq_inventory_branch_sku", "uq_inventory_branch_barcode"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="SKU or barcode already exists in this branch",
            ) from exc
        raise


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


@router.get("/lookup", response_model=InventoryLookupOut)
def lookup_inventory_item(
    branch_id: uuid.UUID = Query(...),
    code: str = Query(..., min_length=1, max_length=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_branch_access(db, current_user, branch_id)
    normalized = code.strip().upper()
    if not normalized:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Barcode or SKU is required")
    item = db.scalar(
        select(InventoryItem).where(
            InventoryItem.restaurant_id == current_user.restaurant_id,
            InventoryItem.branch_id == branch_id,
            InventoryItem.is_active.is_(True),
            InventoryItem.barcode == normalized,
        )
    )
    if item is None:
        item = db.scalar(
            select(InventoryItem).where(
                InventoryItem.restaurant_id == current_user.restaurant_id,
                InventoryItem.branch_id == branch_id,
                InventoryItem.is_active.is_(True),
                InventoryItem.sku == normalized.upper(),
            )
        )
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory item not found for this barcode or SKU")
    return InventoryLookupOut(
        id=item.id,
        branch_id=item.branch_id,
        sku=item.sku,
        barcode=item.barcode,
        name_lo=item.name_lo,
        name_en=item.name_en,
        unit=item.unit,
        current_stock=item.current_stock,
        unit_cost=item.unit_cost,
        is_active=item.is_active,
    )


def _csv_text(value: str | None) -> str:
    text = value or ""
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


@router.get("/export")
def export_inventory(
    branch_id: uuid.UUID = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_branch_access(db, current_user, branch_id)
    items = db.scalars(
        select(InventoryItem)
        .where(
            InventoryItem.restaurant_id == current_user.restaurant_id,
            InventoryItem.branch_id == branch_id,
        )
        .order_by(InventoryItem.sku)
    ).all()
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        ["SKU", "Barcode", "Name (Lao)", "Name (English)", "Category", "Unit", "Stock", "Reorder Level", "Unit Cost (LAK)", "Stock Value (LAK)", "Active"]
    )
    for item in items:
        writer.writerow(
            [
                _csv_text(item.sku),
                _csv_text(item.barcode),
                _csv_text(item.name_lo),
                _csv_text(item.name_en),
                _csv_text(item.category),
                _csv_text(item.unit),
                str(item.current_stock),
                str(item.reorder_level),
                str(item.unit_cost),
                str((item.current_stock * item.unit_cost).quantize(Decimal("0.01"))),
                "true" if item.is_active else "false",
            ]
        )
    filename = f"inventory-{branch_id}.csv"
    return Response(
        content="\ufeff" + output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("", response_model=InventoryItemOut, status_code=status.HTTP_201_CREATED)
def create_inventory_item(
    payload: InventoryItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_branch_access(db, current_user, payload.branch_id)
    clean_sku = payload.sku.strip().upper()
    clean_barcode = payload.barcode.strip().upper() if payload.barcode and payload.barcode.strip() else None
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
    if clean_barcode and db.scalar(
        select(InventoryItem).where(
            InventoryItem.branch_id == payload.branch_id,
            InventoryItem.barcode == clean_barcode,
        )
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Barcode already exists in this branch")

    item = InventoryItem(
        restaurant_id=current_user.restaurant_id,
        branch_id=payload.branch_id,
        sku=clean_sku,
        barcode=clean_barcode,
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
        db.add(
            AuditLog(
                restaurant_id=current_user.restaurant_id,
                actor_id=current_user.id,
                action="inventory.initial_stock_recorded",
                entity_type="inventory_item",
                entity_id=item.id,
                details={"branch_id": str(item.branch_id), "quantity": str(payload.current_stock)},
            )
        )

    _commit_inventory_item(db)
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
    if "barcode" in updates:
        clean_barcode = updates["barcode"].strip().upper() if updates["barcode"] and updates["barcode"].strip() else None
        if clean_barcode and db.scalar(
            select(InventoryItem).where(
                InventoryItem.branch_id == item.branch_id,
                InventoryItem.barcode == clean_barcode,
                InventoryItem.id != item.id,
            )
        ):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Barcode already exists in this branch")
        updates["barcode"] = clean_barcode

    if "name_lo" in updates and updates["name_lo"]:
        updates["name_lo"] = updates["name_lo"].strip()
    if "name_en" in updates:
        updates["name_en"] = updates["name_en"].strip() if updates["name_en"] and updates["name_en"].strip() else None
    if "notes" in updates:
        updates["notes"] = updates["notes"].strip() if updates["notes"] and updates["notes"].strip() else None

    for key, value in updates.items():
        setattr(item, key, value)

    _commit_inventory_item(db)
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
    linked_ingredient = db.scalar(
        select(Ingredient)
        .where(
            Ingredient.inventory_item_id == item.id,
            Ingredient.restaurant_id == current_user.restaurant_id,
            Ingredient.branch_id == item.branch_id,
        )
        .with_for_update()
    )
    item = db.scalar(
        select(InventoryItem)
        .where(InventoryItem.id == item_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ບໍ່ພົບລາຍການວັດຖຸດິບ")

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

    reserved = Decimal(str(db.scalar(
        select(func.coalesce(func.sum(StockReservation.quantity), 0)).where(
            StockReservation.inventory_item_id == item.id,
            StockReservation.status == "reserved",
        )
    ) or 0))
    if after < reserved:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Stock cannot be adjusted below reserved quantity ({reserved})",
        )

    item.current_stock = after
    if linked_ingredient is not None:
        linked_ingredient.current_stock = after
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
    db.add(
        AuditLog(
            restaurant_id=current_user.restaurant_id,
            actor_id=current_user.id,
            action="inventory.stock_adjusted",
            entity_type="inventory_item",
            entity_id=item.id,
            details={
                "branch_id": str(item.branch_id),
                "movement_type": payload.movement_type,
                "quantity_delta": str(delta),
                "balance_before": str(before),
                "balance_after": str(after),
                "reason": payload.reason,
                "ingredient_id": str(linked_ingredient.id) if linked_ingredient else None,
            },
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


def _serialize_transfer(transfer: StockTransfer) -> StockTransferOut:
    return StockTransferOut(
        id=transfer.id,
        source_branch_id=transfer.source_branch_id,
        destination_branch_id=transfer.destination_branch_id,
        status=transfer.status,
        note=transfer.note,
        created_at=transfer.created_at,
        dispatched_at=transfer.dispatched_at,
        received_at=transfer.received_at,
        items=[
            StockTransferItemOut(
                source_inventory_item_id=item.source_inventory_item_id,
                destination_inventory_item_id=item.destination_inventory_item_id,
                sku=item.sku_snapshot,
                name_lo=item.name_lo_snapshot,
                unit=item.unit_snapshot,
                quantity=item.quantity,
                unit_cost=item.unit_cost,
            )
            for item in transfer.items
        ],
    )


def _transfer_audit(
    db: Session,
    transfer: StockTransfer,
    user: User,
    action: str,
) -> None:
    db.add(
        AuditLog(
            restaurant_id=transfer.restaurant_id,
            actor_id=user.id,
            action=action,
            entity_type="stock_transfer",
            entity_id=transfer.id,
            details={
                "source_branch_id": str(transfer.source_branch_id),
                "destination_branch_id": str(transfer.destination_branch_id),
                "status": transfer.status,
                "items": [
                    {"sku": item.sku_snapshot, "quantity": str(item.quantity)}
                    for item in transfer.items
                ],
            },
        )
    )


@router.get("/transfers", response_model=list[StockTransferOut])
def list_stock_transfers(
    branch_id: uuid.UUID = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_branch_access(db, current_user, branch_id)
    transfers = db.scalars(
        select(StockTransfer)
        .where(
            StockTransfer.restaurant_id == current_user.restaurant_id,
            (StockTransfer.source_branch_id == branch_id)
            | (StockTransfer.destination_branch_id == branch_id),
        )
        .order_by(StockTransfer.created_at.desc())
        .limit(100)
    ).all()
    return [_serialize_transfer(transfer) for transfer in transfers]


@router.post("/transfers", response_model=StockTransferOut, status_code=status.HTTP_201_CREATED)
def create_stock_transfer(
    payload: StockTransferCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if payload.source_branch_id == payload.destination_branch_id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Source and destination branches must differ")
    _check_branch_access(db, current_user, payload.source_branch_id)
    _check_branch_access(db, current_user, payload.destination_branch_id)
    source_branch = db.get(Branch, payload.source_branch_id)
    destination_branch = db.get(Branch, payload.destination_branch_id)
    if source_branch is None or destination_branch is None or source_branch.restaurant_id != destination_branch.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Both branches must belong to this restaurant")

    quantities: dict[uuid.UUID, Decimal] = {}
    for line in payload.items:
        quantities[line.source_inventory_item_id] = (
            quantities.get(line.source_inventory_item_id, Decimal("0")) + Decimal(str(line.quantity))
        )

    transfer = StockTransfer(
        restaurant_id=current_user.restaurant_id,
        source_branch_id=source_branch.id,
        destination_branch_id=destination_branch.id,
        status="draft",
        note=payload.note.strip() if payload.note and payload.note.strip() else None,
        created_by=current_user.id,
    )
    for source_id, quantity in quantities.items():
        source_item = db.scalar(
            select(InventoryItem).where(
                InventoryItem.id == source_id,
                InventoryItem.restaurant_id == current_user.restaurant_id,
                InventoryItem.branch_id == source_branch.id,
                InventoryItem.is_active.is_(True),
            )
        )
        if source_item is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source inventory item not found")
        destination_item = db.scalar(
            select(InventoryItem).where(
                InventoryItem.restaurant_id == current_user.restaurant_id,
                InventoryItem.branch_id == destination_branch.id,
                InventoryItem.sku == source_item.sku,
                InventoryItem.is_active.is_(True),
            )
        )
        if destination_item is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Destination branch has no active inventory item for SKU {source_item.sku}",
            )
        if destination_item.unit != source_item.unit:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Inventory unit mismatch for SKU {source_item.sku}",
            )
        transfer.items.append(
            StockTransferItem(
                source_inventory_item_id=source_item.id,
                destination_inventory_item_id=destination_item.id,
                sku_snapshot=source_item.sku,
                name_lo_snapshot=source_item.name_lo,
                unit_snapshot=source_item.unit,
                quantity=quantity,
                unit_cost=source_item.unit_cost,
            )
        )
    db.add(transfer)
    db.flush()
    _transfer_audit(db, transfer, current_user, "inventory.transfer_created")
    db.commit()
    return _serialize_transfer(transfer)


@router.post("/transfers/{transfer_id}/dispatch", response_model=StockTransferOut)
def dispatch_stock_transfer(
    transfer_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    transfer = db.scalar(
        select(StockTransfer).where(
            StockTransfer.id == transfer_id,
            StockTransfer.restaurant_id == current_user.restaurant_id,
        ).with_for_update()
    )
    if transfer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stock transfer not found")
    _check_branch_access(db, current_user, transfer.source_branch_id)
    _check_branch_access(db, current_user, transfer.destination_branch_id)
    if transfer.status in {"in_transit", "received"}:
        return _serialize_transfer(transfer)
    if transfer.status != "draft":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only draft transfers can be dispatched")

    source_ids = sorted({item.source_inventory_item_id for item in transfer.items}, key=str)
    linked_ingredients = db.scalars(
        select(Ingredient)
        .where(
            Ingredient.inventory_item_id.in_(source_ids),
            Ingredient.restaurant_id == current_user.restaurant_id,
            Ingredient.branch_id == transfer.source_branch_id,
        )
        .order_by(Ingredient.id)
        .with_for_update()
    ).all() if source_ids else []
    linked_by_inventory_id = {ingredient.inventory_item_id: ingredient for ingredient in linked_ingredients}
    source_items = {
        item.id: item
        for item in db.scalars(
            select(InventoryItem)
            .where(InventoryItem.id.in_(source_ids))
            .order_by(InventoryItem.id)
            .with_for_update()
        ).all()
    }
    now = datetime.now(timezone.utc)
    for line in transfer.items:
        source_item = source_items.get(line.source_inventory_item_id)
        if source_item is None or source_item.branch_id != transfer.source_branch_id or not source_item.is_active:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Transfer source item is unavailable")
        before = Decimal(str(source_item.current_stock))
        quantity = Decimal(str(line.quantity))
        reserved = Decimal(str(db.scalar(
            select(func.coalesce(func.sum(StockReservation.quantity), 0)).where(
                StockReservation.inventory_item_id == source_item.id,
                StockReservation.status == "reserved",
            )
        ) or 0))
        if before - reserved < quantity:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Insufficient unreserved stock for SKU {line.sku_snapshot}",
            )
        after = before - quantity
        source_item.current_stock = after
        linked_ingredient = linked_by_inventory_id.get(source_item.id)
        if linked_ingredient is not None:
            linked_ingredient.current_stock = after
        db.add(
            InventoryMovement(
                item_id=source_item.id,
                branch_id=transfer.source_branch_id,
                movement_type="stock_transfer_out",
                quantity_delta=-quantity,
                balance_before=before,
                balance_after=after,
                unit_cost=line.unit_cost,
                reason=f"Transfer {transfer.id} dispatched to another branch",
                dedupe_key=f"transfer:{transfer.id}:out:{source_item.id}",
                created_by=current_user.id,
                created_at=now,
            )
        )
    transfer.status = "in_transit"
    transfer.dispatched_by = current_user.id
    transfer.dispatched_at = now
    _transfer_audit(db, transfer, current_user, "inventory.transfer_dispatched")
    db.commit()
    return _serialize_transfer(transfer)


@router.post("/transfers/{transfer_id}/receive", response_model=StockTransferOut)
def receive_stock_transfer(
    transfer_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    transfer = db.scalar(
        select(StockTransfer).where(
            StockTransfer.id == transfer_id,
            StockTransfer.restaurant_id == current_user.restaurant_id,
        ).with_for_update()
    )
    if transfer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stock transfer not found")
    _check_branch_access(db, current_user, transfer.source_branch_id)
    _check_branch_access(db, current_user, transfer.destination_branch_id)
    if transfer.status == "received":
        return _serialize_transfer(transfer)
    if transfer.status != "in_transit":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only in-transit transfers can be received")

    destination_ids = sorted({item.destination_inventory_item_id for item in transfer.items}, key=str)
    linked_ingredients = db.scalars(
        select(Ingredient)
        .where(
            Ingredient.inventory_item_id.in_(destination_ids),
            Ingredient.restaurant_id == current_user.restaurant_id,
            Ingredient.branch_id == transfer.destination_branch_id,
        )
        .order_by(Ingredient.id)
        .with_for_update()
    ).all() if destination_ids else []
    linked_by_inventory_id = {ingredient.inventory_item_id: ingredient for ingredient in linked_ingredients}
    destination_items = {
        item.id: item
        for item in db.scalars(
            select(InventoryItem)
            .where(InventoryItem.id.in_(destination_ids))
            .order_by(InventoryItem.id)
            .with_for_update()
        ).all()
    }
    now = datetime.now(timezone.utc)
    for line in transfer.items:
        destination_item = destination_items.get(line.destination_inventory_item_id)
        if (
            destination_item is None
            or destination_item.branch_id != transfer.destination_branch_id
            or not destination_item.is_active
        ):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Transfer destination item is unavailable")
        before = Decimal(str(destination_item.current_stock))
        quantity = Decimal(str(line.quantity))
        after = before + quantity
        source_value = quantity * Decimal(str(line.unit_cost))
        destination_value = before * Decimal(str(destination_item.unit_cost))
        destination_item.current_stock = after
        linked_ingredient = linked_by_inventory_id.get(destination_item.id)
        if linked_ingredient is not None:
            linked_ingredient.current_stock = after
        if after > 0:
            destination_item.unit_cost = (
                (source_value + destination_value) / after
            ).quantize(Decimal("0.01"))
        db.add(
            InventoryMovement(
                item_id=destination_item.id,
                branch_id=transfer.destination_branch_id,
                movement_type="stock_transfer_in",
                quantity_delta=quantity,
                balance_before=before,
                balance_after=after,
                unit_cost=line.unit_cost,
                reason=f"Transfer {transfer.id} received from another branch",
                dedupe_key=f"transfer:{transfer.id}:in:{destination_item.id}",
                created_by=current_user.id,
                created_at=now,
            )
        )
    transfer.status = "received"
    transfer.received_by = current_user.id
    transfer.received_at = now
    _transfer_audit(db, transfer, current_user, "inventory.transfer_received")
    db.commit()
    return _serialize_transfer(transfer)


@router.post("/transfers/{transfer_id}/cancel", response_model=StockTransferOut)
def cancel_stock_transfer(
    transfer_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    transfer = db.scalar(
        select(StockTransfer).where(
            StockTransfer.id == transfer_id,
            StockTransfer.restaurant_id == current_user.restaurant_id,
        ).with_for_update()
    )
    if transfer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stock transfer not found")
    _check_branch_access(db, current_user, transfer.source_branch_id)
    _check_branch_access(db, current_user, transfer.destination_branch_id)
    if transfer.status == "cancelled":
        return _serialize_transfer(transfer)
    if transfer.status != "draft":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only draft transfers can be cancelled")
    transfer.status = "cancelled"
    _transfer_audit(db, transfer, current_user, "inventory.transfer_cancelled")
    db.commit()
    return _serialize_transfer(transfer)