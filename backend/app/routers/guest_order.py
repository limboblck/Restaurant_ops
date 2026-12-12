import secrets
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, ForeignKey, String, select
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.types import Uuid

from app.database import Base, engine, get_db
from app.dependencies import get_current_user
from app.models import (
    Branch,
    DiningArea,
    DiningTable,
    DiningTableSession,
    KitchenEvent,
    KitchenTicket,
    KitchenTicketItem,
    MenuCategory,
    MenuCategoryKitchenStation,
    MenuItem,
    MenuItemBranch,
    MenuItemKitchenStation,
    MenuModifierGroup,
    MenuModifierOption,
    OrderItem,
    OrderItemModifier,
    Restaurant,
    RestaurantOrder,
    User,
)


class TableQrToken(Base):
    __tablename__ = "table_qr_tokens"

    table_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dining_tables.id", ondelete="CASCADE"), primary_key=True
    )
    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


Base.metadata.create_all(bind=engine, tables=[TableQrToken.__table__])


# --- Schemas ---

class TableQrOut(BaseModel):
    table_id: uuid.UUID
    table_number: str
    token: str
    is_enabled: bool


class GuestModifierOptionOut(BaseModel):
    id: uuid.UUID
    name_lo: str
    name_en: str
    price_delta: Decimal


class GuestModifierGroupOut(BaseModel):
    id: uuid.UUID
    name_lo: str
    name_en: str
    min_selection: int
    max_selection: int
    options: list[GuestModifierOptionOut]


class GuestMenuItemOut(BaseModel):
    id: uuid.UUID
    category_id: uuid.UUID
    name_lo: str
    name_en: str
    description_lo: str | None
    image_url: str | None
    price: Decimal
    modifier_groups: list[GuestModifierGroupOut]


class GuestCategoryOut(BaseModel):
    id: uuid.UUID
    name_lo: str
    name_en: str


class GuestMenuResponse(BaseModel):
    restaurant_name: str
    branch_name: str
    table_id: uuid.UUID
    table_number: str
    area_name: str
    currency: str
    categories: list[GuestCategoryOut]
    items: list[GuestMenuItemOut]


class GuestOrderItemIn(BaseModel):
    menu_item_id: uuid.UUID
    quantity: int = Field(..., ge=1, le=50)
    notes: str | None = Field(default=None, max_length=300)
    modifier_option_ids: list[uuid.UUID] = Field(default_factory=list)


class GuestOrderSubmitIn(BaseModel):
    customer_name: str | None = Field(default=None, max_length=100)
    items: list[GuestOrderItemIn] = Field(..., min_length=1)


class GuestOrderItemOut(BaseModel):
    id: uuid.UUID
    name_lo: str
    quantity: int
    unit_price: Decimal
    line_subtotal: Decimal
    notes: str | None
    kitchen_status: str


class GuestOrderStatusResponse(BaseModel):
    has_active_order: bool
    order_number: str | None = None
    status: str | None = None
    subtotal: Decimal = Decimal("0.00")
    tax_amount: Decimal = Decimal("0.00")
    service_charge: Decimal = Decimal("0.00")
    grand_total: Decimal = Decimal("0.00")
    items: list[GuestOrderItemOut] = Field(default_factory=list)


router = APIRouter(prefix="/api/guest", tags=["Guest QR Ordering"])


def _get_or_create_qr_token(db: Session, table_id: uuid.UUID) -> TableQrToken:
    rec = db.get(TableQrToken, table_id)
    if rec is None:
        rec = TableQrToken(
            table_id=table_id,
            token=secrets.token_urlsafe(16),
            is_enabled=True,
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)
    return rec


def _resolve_table_by_token(db: Session, token: str) -> tuple[DiningTable, Branch, Restaurant]:
    rec = db.scalar(select(TableQrToken).where(TableQrToken.token == token))
    if rec is None or not rec.is_enabled:
        raise HTTPException(status_code=404, detail="QR Code ນີ້ບໍ່ຖືກຕ້ອງ ຫຼື ຖືກປິດການໃຊ້ງານແລ້ວ")

    table = db.get(DiningTable, rec.table_id)
    if table is None or not table.is_active:
        raise HTTPException(status_code=404, detail="ບໍ່ພົບຂໍ້ມູນໂຕະ")

    branch = db.get(Branch, table.branch_id)
    if branch is None or not branch.is_active:
        raise HTTPException(status_code=404, detail="ສາຂານີ້ປິດໃຫ້ບໍລິການຊົ່ວຄາວ")

    restaurant = db.get(Restaurant, branch.restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="ບໍ່ພົບຂໍ້ມູນຮ້ານ")

    return table, branch, restaurant


def _recalculate_order_totals(order: RestaurantOrder, branch: Branch) -> None:
    active_items = [it for it in order.items if it.is_active]
    subtotal = sum((Decimal(str(it.line_subtotal)) for it in active_items), Decimal("0.00"))
    service_charge = (subtotal * Decimal(str(branch.service_charge_rate)) / Decimal("100")).quantize(Decimal("0.01"))
    taxable = subtotal + service_charge
    tax_amount = (taxable * Decimal(str(branch.tax_rate)) / Decimal("100")).quantize(Decimal("0.01"))
    grand_total = subtotal + service_charge + tax_amount

    order.subtotal = subtotal
    order.service_charge_rate = branch.service_charge_rate
    order.service_charge = service_charge
    order.tax_rate = branch.tax_rate
    order.tax_amount = tax_amount
    order.grand_total = grand_total


# --- Staff Endpoints (Manage & Print QR for Tables) ---

@router.get("/tables/{table_id}/qr", response_model=TableQrOut)
def get_table_qr(
    table_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    table = db.get(DiningTable, table_id)
    if table is None:
        raise HTTPException(status_code=404, detail="ບໍ່ພົບໂຕະ")
    branch = db.get(Branch, table.branch_id)
    if branch is None or branch.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=403, detail="ບໍ່ມີສິດເຂົ້າເຖິງໂຕະນີ້")

    rec = _get_or_create_qr_token(db, table.id)
    return TableQrOut(
        table_id=table.id,
        table_number=table.table_number,
        token=rec.token,
        is_enabled=rec.is_enabled,
    )


@router.post("/tables/{table_id}/qr/regenerate", response_model=TableQrOut)
def regenerate_table_qr(
    table_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    table = db.get(DiningTable, table_id)
    if table is None:
        raise HTTPException(status_code=404, detail="ບໍ່ພົບໂຕະ")
    branch = db.get(Branch, table.branch_id)
    if branch is None or branch.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=403, detail="ບໍ່ມີສິດເຂົ້າເຖິງໂຕະນີ້")

    rec = _get_or_create_qr_token(db, table.id)
    rec.token = secrets.token_urlsafe(16)
    rec.is_enabled = True
    db.commit()
    db.refresh(rec)
    return TableQrOut(
        table_id=table.id,
        table_number=table.table_number,
        token=rec.token,
        is_enabled=rec.is_enabled,
    )


# --- Public Guest Endpoints (No Login Required) ---

@router.get("/menu/{token}", response_model=GuestMenuResponse)
def get_guest_menu(token: str, db: Session = Depends(get_db)):
    table, branch, restaurant = _resolve_table_by_token(db, token)
    area = db.get(DiningArea, table.area_id)

    categories = db.scalars(
        select(MenuCategory)
        .where(
            MenuCategory.restaurant_id == restaurant.id,
            MenuCategory.is_active.is_(True),
        )
        .order_by(MenuCategory.sort_order, MenuCategory.name_lo)
    ).all()
    active_cat_ids = {c.id for c in categories}

    raw_items = db.scalars(
        select(MenuItem)
        .where(
            MenuItem.restaurant_id == restaurant.id,
            MenuItem.category_id.in_(active_cat_ids) if active_cat_ids else False,
        )
        .order_by(MenuItem.name_lo)
    ).all()

    overrides = {
        ov.menu_item_id: ov
        for ov in db.scalars(
            select(MenuItemBranch).where(MenuItemBranch.branch_id == branch.id)
        ).all()
    }

    items_out: list[GuestMenuItemOut] = []
    for item in raw_items:
        ov = overrides.get(item.id)
        available = ov.is_available if (ov and ov.is_available is not None) else item.is_available
        if not available:
            continue
        effective_price = ov.price_override if (ov and ov.price_override is not None) else item.price

        groups_out: list[GuestModifierGroupOut] = []
        for grp in item.modifier_groups:
            if not grp.is_active:
                continue
            opts = [
                GuestModifierOptionOut(
                    id=opt.id,
                    name_lo=opt.name_lo,
                    name_en=opt.name_en,
                    price_delta=opt.price_delta,
                )
                for opt in grp.options
                if opt.is_available
            ]
            if opts:
                groups_out.append(
                    GuestModifierGroupOut(
                        id=grp.id,
                        name_lo=grp.name_lo,
                        name_en=grp.name_en,
                        min_selection=grp.min_selection,
                        max_selection=grp.max_selection,
                        options=opts,
                    )
                )

        items_out.append(
            GuestMenuItemOut(
                id=item.id,
                category_id=item.category_id,
                name_lo=item.name_lo,
                name_en=item.name_en,
                description_lo=item.description_lo,
                image_url=item.image_url,
                price=effective_price,
                modifier_groups=groups_out,
            )
        )

    return GuestMenuResponse(
        restaurant_name=restaurant.name_lo or restaurant.name,
        branch_name=branch.name,
        table_id=table.id,
        table_number=table.table_number,
        area_name=area.name_lo if area else "",
        currency="LAK",
        categories=[
            GuestCategoryOut(id=c.id, name_lo=c.name_lo, name_en=c.name_en)
            for c in categories
        ],
        items=items_out,
    )


@router.get("/orders/{token}", response_model=GuestOrderStatusResponse)
def get_guest_table_order(token: str, db: Session = Depends(get_db)):
    table, branch, _ = _resolve_table_by_token(db, token)

    session = db.scalar(
        select(DiningTableSession).where(
            DiningTableSession.table_id == table.id,
            DiningTableSession.closed_at.is_(None),
        )
    )
    if session is None:
        return GuestOrderStatusResponse(has_active_order=False)

    order = db.scalar(
        select(RestaurantOrder)
        .where(
            RestaurantOrder.table_session_id == session.id,
            RestaurantOrder.status.notin_(["completed", "cancelled"]),
        )
        .order_by(RestaurantOrder.created_at.desc())
    )
    if order is None:
        return GuestOrderStatusResponse(has_active_order=False)

    items_out: list[GuestOrderItemOut] = []
    for it in order.items:
        if not it.is_active:
            continue
        ticket_item = db.scalar(
            select(KitchenTicketItem)
            .where(
                KitchenTicketItem.order_item_id == it.id,
                KitchenTicketItem.action == "add",
            )
            .order_by(KitchenTicketItem.created_at.desc())
        )
        k_status = ticket_item.status if ticket_item else "pending"
        items_out.append(
            GuestOrderItemOut(
                id=it.id,
                name_lo=it.name_lo_snapshot,
                quantity=it.quantity,
                unit_price=it.unit_price,
                line_subtotal=it.line_subtotal,
                notes=it.notes,
                kitchen_status=k_status,
            )
        )

    return GuestOrderStatusResponse(
        has_active_order=True,
        order_number=order.order_number,
        status=order.status,
        subtotal=order.subtotal,
        tax_amount=order.tax_amount,
        service_charge=order.service_charge,
        grand_total=order.grand_total,
        items=items_out,
    )


@router.post("/orders/{token}", response_model=GuestOrderStatusResponse, status_code=status.HTTP_201_CREATED)
def submit_guest_order(
    token: str,
    payload: GuestOrderSubmitIn,
    db: Session = Depends(get_db),
):
    table, branch, restaurant = _resolve_table_by_token(db, token)

    system_user = db.scalar(
        select(User)
        .where(User.restaurant_id == restaurant.id, User.is_active.is_(True))
        .order_by(User.created_at.asc())
    )
    if system_user is None:
        raise HTTPException(status_code=500, detail="ບໍ່ພົບບັນຊີລະບົບສຳລັບຮັບອໍເດີ")

    now = datetime.now(timezone.utc)

    # 1. Ensure active table session
    session = db.scalar(
        select(DiningTableSession).where(
            DiningTableSession.table_id == table.id,
            DiningTableSession.closed_at.is_(None),
        )
    )
    if session is None:
        session = DiningTableSession(
            table_id=table.id,
            customer_name=payload.customer_name.strip() if payload.customer_name and payload.customer_name.strip() else f"ລູກຄ້າໂຕະ {table.table_number}",
            party_size=min(max(table.capacity, 1), 50),
            opened_at=now,
            opened_by=system_user.id,
        )
        db.add(session)
        table.status = "occupied"
        db.flush()

    # 2. Find or create open dine-in order for this table session
    order = db.scalar(
        select(RestaurantOrder)
        .where(
            RestaurantOrder.table_session_id == session.id,
            RestaurantOrder.status.notin_(["completed", "cancelled"]),
        )
        .order_by(RestaurantOrder.created_at.desc())
    )

    if order is None:
        branch.order_sequence = (branch.order_sequence or 0) + 1
        date_str = now.strftime("%Y%m%d")
        order_number = f"{branch.code}-{date_str}-{branch.order_sequence:04d}"
        order = RestaurantOrder(
            branch_id=branch.id,
            table_session_id=session.id,
            order_number=order_number,
            order_type="dine_in",
            status="sent_to_kitchen",
            payment_status="unpaid",
            customer_name=payload.customer_name.strip() if payload.customer_name and payload.customer_name.strip() else session.customer_name,
            submitted_at=now,
            created_by=system_user.id,
            updated_by=system_user.id,
        )
        db.add(order)
        db.flush()
    else:
        order.revision_number += 1
        order.updated_by = system_user.id
        if order.status in ("draft", "confirmed", "ready", "served"):
            order.status = "sent_to_kitchen"

    # 3. Add items & group by kitchen station
    station_buckets: dict[uuid.UUID | None, list[OrderItem]] = {}

    for line in payload.items:
        menu_item = db.get(MenuItem, line.menu_item_id)
        if menu_item is None or menu_item.restaurant_id != restaurant.id:
            raise HTTPException(status_code=404, detail="ບໍ່ພົບລາຍການອາຫານ")

        ov = db.get(MenuItemBranch, (menu_item.id, branch.id))
        base_price = ov.price_override if (ov and ov.price_override is not None) else menu_item.price

        mod_rows: list[OrderItemModifier] = []
        mod_extra = Decimal("0.00")
        for opt_id in line.modifier_option_ids:
            opt = db.get(MenuModifierOption, opt_id)
            if opt and opt.is_available:
                grp = db.get(MenuModifierGroup, opt.group_id)
                mod_extra += Decimal(str(opt.price_delta))
                mod_rows.append(
                    OrderItemModifier(
                        modifier_option_id=opt.id,
                        group_name_lo_snapshot=grp.name_lo if grp else "ຕົວເລືອກ",
                        group_name_en_snapshot=grp.name_en if grp else "Option",
                        name_lo_snapshot=opt.name_lo,
                        name_en_snapshot=opt.name_en,
                        unit_price=opt.price_delta,
                        quantity=1,
                    )
                )

        unit_price = Decimal(str(base_price)) + mod_extra
        line_subtotal = (unit_price * line.quantity).quantize(Decimal("0.01"))

        oi = OrderItem(
            order_id=order.id,
            menu_item_id=menu_item.id,
            name_lo_snapshot=menu_item.name_lo,
            name_en_snapshot=menu_item.name_en,
            image_url_snapshot=menu_item.image_url,
            unit_price=unit_price,
            quantity=line.quantity,
            notes=line.notes.strip() if line.notes and line.notes.strip() else None,
            line_subtotal=line_subtotal,
            kitchen_submitted_at=now,
        )
        oi.modifiers = mod_rows
        order.items.append(oi)
        db.flush()

        item_station = db.get(MenuItemKitchenStation, (menu_item.id, branch.id))
        cat_station = db.get(MenuCategoryKitchenStation, (menu_item.category_id, branch.id))
        station_id = (
            item_station.station_id
            if item_station
            else (cat_station.station_id if cat_station else None)
        )
        station_buckets.setdefault(station_id, []).append(oi)

    _recalculate_order_totals(order, branch)

    # 4. Create Kitchen Tickets so kitchen screen updates immediately
    existing_tickets = db.scalars(
        select(KitchenTicket).where(KitchenTicket.order_id == order.id)
    ).all()
    next_sub = max((t.submission_number for t in existing_tickets), default=0) + 1

    for station_id, bucket_items in station_buckets.items():
        ticket = KitchenTicket(
            order_id=order.id,
            station_id=station_id,
            submission_number=next_sub,
            status="pending",
            submitted_by=system_user.id,
        )
        db.add(ticket)
        db.flush()

        for oi in bucket_items:
            mod_text = ", ".join(m.name_lo_snapshot for m in oi.modifiers)
            combined_notes = " | ".join(filter(None, [mod_text, oi.notes])) or None
            db.add(
                KitchenTicketItem(
                    ticket_id=ticket.id,
                    order_item_id=oi.id,
                    action="add",
                    status="pending",
                    name_lo_snapshot=oi.name_lo_snapshot,
                    name_en_snapshot=oi.name_en_snapshot,
                    quantity=oi.quantity,
                    notes=combined_notes,
                )
            )

        db.add(
            KitchenEvent(
                branch_id=branch.id,
                station_id=station_id,
                event_type="ticket_created",
                payload={
                    "order_id": str(order.id),
                    "order_number": order.order_number,
                    "table_number": table.table_number,
                    "source": "qr_guest",
                },
            )
        )

    db.commit()
    return get_guest_table_order(token, db)