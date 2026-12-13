import uuid
from datetime import date, datetime, time, timedelta, timezone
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
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.database import Base, get_db
from app.dependencies import get_current_user
from app.models import AuditLog, Branch, Ingredient, TimestampMixin, User
from app.routers.inventory import InventoryItem, InventoryMovement


class Supplier(Base, TimestampMixin):
    __tablename__ = "suppliers"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "name", name="uq_suppliers_restaurant_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    contact_person: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(320))
    address: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class PurchaseOrder(Base, TimestampMixin):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("branch_id", "po_number", name="uq_po_branch_number"),
        CheckConstraint("status IN ('ordered', 'received', 'cancelled')", name="ck_po_status"),
        CheckConstraint("total_amount >= 0", name="ck_po_total_nonnegative"),
        Index("ix_po_branch_status_created", "branch_id", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    po_number: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="ordered", nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    ordered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    received_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )

    supplier: Mapped["Supplier"] = relationship()
    items: Mapped[list["PurchaseOrderItem"]] = relationship(
        back_populates="purchase_order", cascade="all, delete-orphan"
    )


class PurchaseOrderItem(Base):
    __tablename__ = "purchase_order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_po_item_qty_positive"),
        CheckConstraint("unit_cost >= 0", name="ck_po_item_cost_nonnegative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    inventory_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False
    )
    sku_snapshot: Mapped[str] = mapped_column(String(50), nullable=False)
    name_lo_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_snapshot: Mapped[str] = mapped_column(String(30), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    purchase_order: Mapped["PurchaseOrder"] = relationship(back_populates="items")


# --- Schemas ---

class SupplierCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    contact_person: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=320)
    address: str | None = None
    notes: str | None = None


class SupplierUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    contact_person: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=320)
    address: str | None = None
    notes: str | None = None
    is_active: bool | None = None


class SupplierOut(BaseModel):
    id: uuid.UUID
    restaurant_id: uuid.UUID
    name: str
    contact_person: str | None
    phone: str | None
    email: str | None
    address: str | None
    notes: str | None
    is_active: bool


class PurchaseOrderItemCreate(BaseModel):
    inventory_item_id: uuid.UUID
    quantity: Decimal = Field(..., gt=0)
    unit_cost: Decimal = Field(..., ge=0)


class PurchaseOrderCreate(BaseModel):
    branch_id: uuid.UUID
    supplier_id: uuid.UUID
    notes: str | None = None
    receive_immediately: bool = False
    items: list[PurchaseOrderItemCreate] = Field(..., min_length=1)


class PurchaseOrderItemOut(BaseModel):
    id: uuid.UUID
    inventory_item_id: uuid.UUID
    sku_snapshot: str
    name_lo_snapshot: str
    unit_snapshot: str
    quantity: Decimal
    unit_cost: Decimal
    line_total: Decimal


class PurchaseOrderOut(BaseModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    supplier_id: uuid.UUID
    supplier_name: str
    po_number: str
    status: str
    total_amount: Decimal
    notes: str | None
    ordered_at: datetime
    received_at: datetime | None
    items: list[PurchaseOrderItemOut]


class PurchaseReportBucket(BaseModel):
    key: str
    label: str
    order_count: int
    total_amount: Decimal


class PurchaseReportOut(BaseModel):
    branch_id: uuid.UUID
    date_from: date | None
    date_to: date | None
    supplier_id: uuid.UUID | None
    status_filter: str
    order_count: int
    total_amount: Decimal
    by_status: list[PurchaseReportBucket]
    by_supplier: list[PurchaseReportBucket]


router = APIRouter(prefix="/api/purchasing", tags=["Purchasing"])


def _check_branch_access(db: Session, current_user: User, branch_id: uuid.UUID) -> Branch:
    branch = db.get(Branch, branch_id)
    if branch is None or branch.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ບໍ່ພົບຂໍ້ມູນສາຂາ")
    if current_user.user_branches and branch_id not in {b.branch_id for b in current_user.user_branches}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="ບໍ່ມີສິດເຂົ້າເຖິງສາຂານີ້")
    return branch


def _serialize_supplier(s: Supplier) -> SupplierOut:
    return SupplierOut(
        id=s.id,
        restaurant_id=s.restaurant_id,
        name=s.name,
        contact_person=s.contact_person,
        phone=s.phone,
        email=s.email,
        address=s.address,
        notes=s.notes,
        is_active=s.is_active,
    )


def _serialize_po(po: PurchaseOrder) -> PurchaseOrderOut:
    return PurchaseOrderOut(
        id=po.id,
        branch_id=po.branch_id,
        supplier_id=po.supplier_id,
        supplier_name=po.supplier.name if po.supplier else "Supplier",
        po_number=po.po_number,
        status=po.status,
        total_amount=po.total_amount,
        notes=po.notes,
        ordered_at=po.ordered_at,
        received_at=po.received_at,
        items=[
            PurchaseOrderItemOut(
                id=it.id,
                inventory_item_id=it.inventory_item_id,
                sku_snapshot=it.sku_snapshot,
                name_lo_snapshot=it.name_lo_snapshot,
                unit_snapshot=it.unit_snapshot,
                quantity=it.quantity,
                unit_cost=it.unit_cost,
                line_total=it.line_total,
            )
            for it in po.items
        ],
    )


def _apply_receive_to_inventory(db: Session, po: PurchaseOrder, receiver_id: uuid.UUID) -> None:
    lines = list(po.items)
    inventory_ids = sorted({line.inventory_item_id for line in lines}, key=str)
    linked_ingredients = db.scalars(
        select(Ingredient)
        .where(
            Ingredient.inventory_item_id.in_(inventory_ids),
            Ingredient.restaurant_id == po.restaurant_id,
            Ingredient.branch_id == po.branch_id,
        )
        .order_by(Ingredient.id)
        .with_for_update()
    ).all() if inventory_ids else []
    linked_by_inventory_id = {ingredient.inventory_item_id: ingredient for ingredient in linked_ingredients}
    inventory_items = {
        item.id: item
        for item in db.scalars(
            select(InventoryItem)
            .where(InventoryItem.id.in_(inventory_ids))
            .order_by(InventoryItem.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
    } if inventory_ids else {}

    for line in lines:
        inv_item = inventory_items.get(line.inventory_item_id)
        if inv_item is None:
            raise HTTPException(
                status_code=404,
                detail=f"ບໍ່ພົບລາຍການວັດຖຸດິບ {line.name_lo_snapshot} ໃນສາງ",
            )
        before = Decimal(str(inv_item.current_stock))
        qty = Decimal(str(line.quantity))
        after = before + qty

        inv_item.current_stock = after
        if line.unit_cost > 0:
            inv_item.unit_cost = line.unit_cost
        linked_ingredient = linked_by_inventory_id.get(inv_item.id)
        if linked_ingredient is not None:
            linked_ingredient.current_stock = after
            linked_ingredient.cost_per_unit = inv_item.unit_cost

        db.add(
            InventoryMovement(
                item_id=inv_item.id,
                branch_id=po.branch_id,
                movement_type="stock_in",
                quantity_delta=qty,
                balance_before=before,
                balance_after=after,
                unit_cost=line.unit_cost,
                reason=f"ຮັບສິນຄ້າຈາກໃບສັ່ງຊື້ {po.po_number} ({po.supplier.name if po.supplier else ''})",
                dedupe_key=f"purchase-order:{po.id}:{inv_item.id}",
                created_by=receiver_id,
            )
        )

    po.status = "received"
    po.received_at = datetime.now(timezone.utc)
    po.received_by = receiver_id
    db.add(
        AuditLog(
            restaurant_id=po.restaurant_id,
            actor_id=receiver_id,
            action="purchasing.order_received",
            entity_type="purchase_order",
            entity_id=po.id,
            details={
                "branch_id": str(po.branch_id),
                "po_number": po.po_number,
                "total_amount": str(po.total_amount),
                "items": [
                    {"inventory_item_id": str(line.inventory_item_id), "quantity": str(line.quantity)}
                    for line in lines
                ],
            },
        )
    )


# --- Suppliers Endpoints ---

@router.get("/suppliers", response_model=list[SupplierOut])
def list_suppliers(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = db.scalars(
        select(Supplier)
        .where(Supplier.restaurant_id == current_user.restaurant_id)
        .order_by(Supplier.name)
    ).all()
    return [_serialize_supplier(s) for s in rows]


@router.post("/suppliers", response_model=SupplierOut, status_code=status.HTTP_201_CREATED)
def create_supplier(
    payload: SupplierCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    clean_name = payload.name.strip()
    dup = db.scalar(
        select(Supplier).where(
            Supplier.restaurant_id == current_user.restaurant_id,
            Supplier.name == clean_name,
        )
    )
    if dup:
        raise HTTPException(status_code=409, detail="ຊື່ຜູ້ສະໜອງນີ້ມີໃນລະບົບແລ້ວ")

    supplier = Supplier(
        restaurant_id=current_user.restaurant_id,
        name=clean_name,
        contact_person=payload.contact_person.strip() if payload.contact_person and payload.contact_person.strip() else None,
        phone=payload.phone.strip() if payload.phone and payload.phone.strip() else None,
        email=payload.email.strip() if payload.email and payload.email.strip() else None,
        address=payload.address.strip() if payload.address and payload.address.strip() else None,
        notes=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
    )
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return _serialize_supplier(supplier)


@router.patch("/suppliers/{supplier_id}", response_model=SupplierOut)
def update_supplier(
    supplier_id: uuid.UUID,
    payload: SupplierUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    supplier = db.get(Supplier, supplier_id)
    if supplier is None or supplier.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=404, detail="ບໍ່ພົບຂໍ້ມູນຜູ້ສະໜອງ")

    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"]:
        clean_name = updates["name"].strip()
        dup = db.scalar(
            select(Supplier).where(
                Supplier.restaurant_id == current_user.restaurant_id,
                Supplier.name == clean_name,
                Supplier.id != supplier.id,
            )
        )
        if dup:
            raise HTTPException(status_code=409, detail="ຊື່ຜູ້ສະໜອງນີ້ມີໃນລະບົບແລ້ວ")
        updates["name"] = clean_name

    for k in ("contact_person", "phone", "email", "address", "notes"):
        if k in updates:
            updates[k] = updates[k].strip() if updates[k] and updates[k].strip() else None

    for key, value in updates.items():
        setattr(supplier, key, value)

    db.commit()
    db.refresh(supplier)
    return _serialize_supplier(supplier)


# --- Purchase Orders Endpoints ---

@router.get("/orders", response_model=list[PurchaseOrderOut])
def list_purchase_orders(
    branch_id: uuid.UUID = Query(...),
    status_filter: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_branch_access(db, current_user, branch_id)
    stmt = select(PurchaseOrder).where(
        PurchaseOrder.restaurant_id == current_user.restaurant_id,
        PurchaseOrder.branch_id == branch_id,
    )
    if status_filter and status_filter != "all":
        stmt = stmt.where(PurchaseOrder.status == status_filter)
    rows = db.scalars(stmt.order_by(PurchaseOrder.created_at.desc())).all()
    return [_serialize_po(po) for po in rows]


@router.get("/reports/summary", response_model=PurchaseReportOut)
def purchasing_report(
    branch_id: uuid.UUID = Query(...),
    supplier_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    status_filter: str = Query(default="all", pattern="^(all|ordered|received|cancelled)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_branch_access(db, current_user, branch_id)
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="date_from must be on or before date_to")
    if supplier_id is not None and db.scalar(
        select(Supplier.id).where(
            Supplier.id == supplier_id,
            Supplier.restaurant_id == current_user.restaurant_id,
        )
    ) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found")

    filters = [
        PurchaseOrder.restaurant_id == current_user.restaurant_id,
        PurchaseOrder.branch_id == branch_id,
    ]
    if supplier_id is not None:
        filters.append(PurchaseOrder.supplier_id == supplier_id)
    if status_filter != "all":
        filters.append(PurchaseOrder.status == status_filter)
    if date_from is not None:
        filters.append(
            PurchaseOrder.ordered_at >= datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        )
    if date_to is not None:
        filters.append(
            PurchaseOrder.ordered_at < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=timezone.utc)
        )

    totals = db.execute(
        select(func.count(PurchaseOrder.id), func.coalesce(func.sum(PurchaseOrder.total_amount), 0))
        .where(*filters)
    ).one()
    status_rows = db.execute(
        select(
            PurchaseOrder.status,
            func.count(PurchaseOrder.id),
            func.coalesce(func.sum(PurchaseOrder.total_amount), 0),
        )
        .where(*filters)
        .group_by(PurchaseOrder.status)
        .order_by(PurchaseOrder.status)
    ).all()
    supplier_rows = db.execute(
        select(
            Supplier.id,
            Supplier.name,
            func.count(PurchaseOrder.id),
            func.coalesce(func.sum(PurchaseOrder.total_amount), 0),
        )
        .join(PurchaseOrder, PurchaseOrder.supplier_id == Supplier.id)
        .where(*filters)
        .group_by(Supplier.id, Supplier.name)
        .order_by(Supplier.name)
    ).all()

    return PurchaseReportOut(
        branch_id=branch_id,
        date_from=date_from,
        date_to=date_to,
        supplier_id=supplier_id,
        status_filter=status_filter,
        order_count=totals[0],
        total_amount=totals[1],
        by_status=[
            PurchaseReportBucket(key=row[0], label=row[0], order_count=row[1], total_amount=row[2])
            for row in status_rows
        ],
        by_supplier=[
            PurchaseReportBucket(key=str(row[0]), label=row[1], order_count=row[2], total_amount=row[3])
            for row in supplier_rows
        ],
    )


@router.post("/orders", response_model=PurchaseOrderOut, status_code=status.HTTP_201_CREATED)
def create_purchase_order(
    payload: PurchaseOrderCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    branch = _check_branch_access(db, current_user, payload.branch_id)
    supplier = db.get(Supplier, payload.supplier_id)
    if supplier is None or supplier.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=404, detail="ບໍ່ພົບຂໍ້ມູນຜູ້ສະໜອງ")

    existing_count = db.scalar(
        select(func.count(PurchaseOrder.id)).where(PurchaseOrder.branch_id == branch.id)
    ) or 0
    date_part = datetime.now(timezone.utc).strftime("%Y%m%d")
    po_number = f"PO-{branch.code}-{date_part}-{int(existing_count) + 1:03d}"

    po = PurchaseOrder(
        restaurant_id=current_user.restaurant_id,
        branch_id=branch.id,
        supplier_id=supplier.id,
        po_number=po_number,
        status="ordered",
        notes=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
        created_by=current_user.id,
    )
    po.supplier = supplier

    merged_lines: dict[uuid.UUID, tuple[Decimal, Decimal]] = {}
    for line in payload.items:
        qty = Decimal(str(line.quantity))
        cost = Decimal(str(line.unit_cost))
        if line.inventory_item_id in merged_lines:
            prev_qty, _ = merged_lines[line.inventory_item_id]
            merged_lines[line.inventory_item_id] = (prev_qty + qty, cost)
        else:
            merged_lines[line.inventory_item_id] = (qty, cost)

    grand_total = Decimal("0.00")
    for inv_item_id, (qty, cost) in merged_lines.items():
        inv_item = db.get(InventoryItem, inv_item_id)
        if inv_item is None or inv_item.branch_id != branch.id:
            raise HTTPException(status_code=404, detail="ບໍ່ພົບລາຍການວັດຖຸດິບໃນສາຂານີ້")

        line_total = (qty * cost).quantize(Decimal("0.01"))
        grand_total += line_total

        po.items.append(
            PurchaseOrderItem(
                inventory_item_id=inv_item.id,
                sku_snapshot=inv_item.sku,
                name_lo_snapshot=inv_item.name_lo,
                unit_snapshot=inv_item.unit,
                quantity=qty,
                unit_cost=cost,
                line_total=line_total,
            )
        )

    po.total_amount = grand_total
    db.add(po)
    db.flush()

    if payload.receive_immediately:
        _apply_receive_to_inventory(db, po, current_user.id)

    db.commit()
    db.refresh(po)
    return _serialize_po(po)


@router.post("/orders/{po_id}/receive", response_model=PurchaseOrderOut)
def receive_purchase_order(
    po_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    po = db.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id, PurchaseOrder.restaurant_id == current_user.restaurant_id)
        .with_for_update()
    )
    if po is None:
        raise HTTPException(status_code=404, detail="ບໍ່ພົບໃບສັ່ງຊື້")
    _check_branch_access(db, current_user, po.branch_id)

    if po.status == "received":
        raise HTTPException(status_code=400, detail="ໃບສັ່ງຊື້ນີ້ໄດ້ຮັບສິນຄ້າເຂົ້າສາງແລ້ວ")
    if po.status == "cancelled":
        raise HTTPException(status_code=400, detail="ບໍ່ສາມາດຮັບສິນຄ້າຈາກໃບສັ່ງຊື້ທີ່ຍົກເລີກແລ້ວ")

    _apply_receive_to_inventory(db, po, current_user.id)
    db.commit()
    db.refresh(po)
    return _serialize_po(po)


@router.post("/orders/{po_id}/cancel", response_model=PurchaseOrderOut)
def cancel_purchase_order(
    po_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    po = db.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id, PurchaseOrder.restaurant_id == current_user.restaurant_id)
        .with_for_update()
    )
    if po is None:
        raise HTTPException(status_code=404, detail="ບໍ່ພົບໃບສັ່ງຊື້")
    _check_branch_access(db, current_user, po.branch_id)

    if po.status != "ordered":
        raise HTTPException(status_code=400, detail="ສາມາດຍົກເລີກໄດ້ສະເພາະໃບສັ່ງຊື້ທີ່ກຳລັງລໍຖ້າຮັບສິນຄ້າເທົ່ານັ້ນ")

    po.status = "cancelled"
    db.add(
        AuditLog(
            restaurant_id=po.restaurant_id,
            actor_id=current_user.id,
            action="purchasing.order_cancelled",
            entity_type="purchase_order",
            entity_id=po.id,
            details={"branch_id": str(po.branch_id), "po_number": po.po_number},
        )
    )
    db.commit()
    db.refresh(po)
    return _serialize_po(po)