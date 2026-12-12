import uuid
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import (
    Boolean,
    Date,
    ForeignKey,
    Integer,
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
from app.models import Branch, RestaurantOrder, TimestampMixin, User


class Customer(Base, TimestampMixin):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "phone", name="uq_customers_restaurant_phone"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    email: Mapped[str | None] = mapped_column(String(320))
    tier: Mapped[str] = mapped_column(String(30), default="general", nullable=False)
    loyalty_points: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    birth_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


# Ensure table exists automatically on startup
Base.metadata.create_all(bind=engine, tables=[Customer.__table__])


class CustomerCreate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=200)
    phone: str = Field(..., min_length=3, max_length=50)
    email: str | None = Field(default=None, max_length=320)
    tier: str = Field(default="general", max_length=30)
    loyalty_points: int = Field(default=0, ge=0)
    birth_date: date | None = None
    notes: str | None = None


class CustomerUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = Field(default=None, min_length=3, max_length=50)
    email: str | None = Field(default=None, max_length=320)
    tier: str | None = Field(default=None, max_length=30)
    loyalty_points: int | None = Field(default=None, ge=0)
    birth_date: date | None = None
    notes: str | None = None
    is_active: bool | None = None


class PointsAdjustRequest(BaseModel):
    delta: int = Field(..., description="Positive to add points, negative to redeem/deduct")
    reason: str | None = Field(default=None, max_length=300)


class CustomerOrderHistoryItem(BaseModel):
    id: uuid.UUID
    order_number: str
    order_type: str
    status: str
    payment_status: str
    grand_total: Decimal
    created_at: datetime


class CustomerOut(BaseModel):
    id: uuid.UUID
    restaurant_id: uuid.UUID
    full_name: str
    phone: str
    email: str | None
    tier: str
    loyalty_points: int
    birth_date: date | None
    notes: str | None
    is_active: bool
    total_orders: int = 0
    total_spent: Decimal = Decimal("0.00")
    last_order_at: datetime | None = None


class CustomerDetailOut(CustomerOut):
    recent_orders: list[CustomerOrderHistoryItem] = []


router = APIRouter(prefix="/api/customers", tags=["Customers"])


def _normalize_phone(phone: str) -> str:
    return "".join(ch for ch in phone.strip() if ch.isdigit() or ch == "+")


def _order_stats_by_phone(db: Session, restaurant_id: uuid.UUID) -> dict[str, tuple[int, Decimal, datetime | None]]:
    branch_ids = db.scalars(select(Branch.id).where(Branch.restaurant_id == restaurant_id)).all()
    if not branch_ids:
        return {}
    rows = db.execute(
        select(
            RestaurantOrder.customer_phone,
            func.count(RestaurantOrder.id),
            func.coalesce(func.sum(RestaurantOrder.grand_total), 0),
            func.max(RestaurantOrder.created_at),
        )
        .where(
            RestaurantOrder.branch_id.in_(branch_ids),
            RestaurantOrder.customer_phone.is_not(None),
            RestaurantOrder.status != "cancelled",
        )
        .group_by(RestaurantOrder.customer_phone)
    ).all()

    stats: dict[str, tuple[int, Decimal, datetime | None]] = {}
    for phone_val, count_val, sum_val, last_dt in rows:
        if phone_val:
            key = _normalize_phone(phone_val)
            prev_count, prev_sum, prev_dt = stats.get(key, (0, Decimal("0.00"), None))
            latest = max(filter(None, [prev_dt, last_dt]), default=None)
            stats[key] = (prev_count + int(count_val or 0), prev_sum + Decimal(str(sum_val or 0)), latest)
    return stats


def _serialize_customer(
    customer: Customer,
    stats: dict[str, tuple[int, Decimal, datetime | None]],
) -> CustomerOut:
    total_orders, total_spent, last_order_at = stats.get(
        _normalize_phone(customer.phone), (0, Decimal("0.00"), None)
    )
    return CustomerOut(
        id=customer.id,
        restaurant_id=customer.restaurant_id,
        full_name=customer.full_name,
        phone=customer.phone,
        email=customer.email,
        tier=customer.tier,
        loyalty_points=customer.loyalty_points,
        birth_date=customer.birth_date,
        notes=customer.notes,
        is_active=customer.is_active,
        total_orders=total_orders,
        total_spent=total_spent,
        last_order_at=last_order_at,
    )


@router.get("", response_model=list[CustomerOut])
def list_customers(
    q: str | None = Query(default=None),
    tier: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    stmt = select(Customer).where(Customer.restaurant_id == current_user.restaurant_id)
    if tier and tier != "all":
        stmt = stmt.where(Customer.tier == tier)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            (Customer.full_name.ilike(like))
            | (Customer.phone.ilike(like))
            | (Customer.email.ilike(like))
        )
    customers = db.scalars(stmt.order_by(Customer.created_at.desc())).all()
    stats = _order_stats_by_phone(db, current_user.restaurant_id)
    return [_serialize_customer(c, stats) for c in customers]


@router.get("/{customer_id}", response_model=CustomerDetailOut)
def get_customer_detail(
    customer_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    customer = db.get(Customer, customer_id)
    if customer is None or customer.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ບໍ່ພົບຂໍ້ມູນລູກຄ້າ")

    stats = _order_stats_by_phone(db, current_user.restaurant_id)
    base_out = _serialize_customer(customer, stats)

    branch_ids = db.scalars(
        select(Branch.id).where(Branch.restaurant_id == current_user.restaurant_id)
    ).all()
    norm_phone = _normalize_phone(customer.phone)

    orders = []
    if branch_ids and norm_phone:
        candidate_orders = db.scalars(
            select(RestaurantOrder)
            .where(
                RestaurantOrder.branch_id.in_(branch_ids),
                RestaurantOrder.customer_phone.is_not(None),
            )
            .order_by(RestaurantOrder.created_at.desc())
            .limit(100)
        ).all()
        matched = [
            o for o in candidate_orders if o.customer_phone and _normalize_phone(o.customer_phone) == norm_phone
        ][:20]
        orders = [
            CustomerOrderHistoryItem(
                id=o.id,
                order_number=o.order_number,
                order_type=o.order_type,
                status=o.status,
                payment_status=o.payment_status,
                grand_total=o.grand_total,
                created_at=o.created_at,
            )
            for o in matched
        ]

    return CustomerDetailOut(**base_out.model_dump(), recent_orders=orders)


@router.post("", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    clean_phone = payload.phone.strip()
    existing = db.scalar(
        select(Customer).where(
            Customer.restaurant_id == current_user.restaurant_id,
            Customer.phone == clean_phone,
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="ເບີໂທລະສັບນີ້ມີໃນລະບົບສະມາຊິກແລ້ວ",
        )

    customer = Customer(
        restaurant_id=current_user.restaurant_id,
        full_name=payload.full_name.strip(),
        phone=clean_phone,
        email=payload.email.strip() if payload.email and payload.email.strip() else None,
        tier=payload.tier or "general",
        loyalty_points=payload.loyalty_points,
        birth_date=payload.birth_date,
        notes=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
    )
    db.add(customer)
    db.commit()
    db.refresh(customer)
    stats = _order_stats_by_phone(db, current_user.restaurant_id)
    return _serialize_customer(customer, stats)


@router.patch("/{customer_id}", response_model=CustomerOut)
def update_customer(
    customer_id: uuid.UUID,
    payload: CustomerUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    customer = db.get(Customer, customer_id)
    if customer is None or customer.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ບໍ່ພົບຂໍ້ມູນລູກຄ້າ")

    updates = payload.model_dump(exclude_unset=True)
    if "phone" in updates and updates["phone"]:
        clean_phone = updates["phone"].strip()
        dup = db.scalar(
            select(Customer).where(
                Customer.restaurant_id == current_user.restaurant_id,
                Customer.phone == clean_phone,
                Customer.id != customer.id,
            )
        )
        if dup:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="ເບີໂທລະສັບນີ້ມີໃນລະບົບສະມາຊິກແລ້ວ",
            )
        updates["phone"] = clean_phone

    if "full_name" in updates and updates["full_name"]:
        updates["full_name"] = updates["full_name"].strip()
    if "email" in updates:
        updates["email"] = updates["email"].strip() if updates["email"] and updates["email"].strip() else None
    if "notes" in updates:
        updates["notes"] = updates["notes"].strip() if updates["notes"] and updates["notes"].strip() else None

    for key, value in updates.items():
        setattr(customer, key, value)

    db.commit()
    db.refresh(customer)
    stats = _order_stats_by_phone(db, current_user.restaurant_id)
    return _serialize_customer(customer, stats)


@router.post("/{customer_id}/points", response_model=CustomerOut)
def adjust_customer_points(
    customer_id: uuid.UUID,
    payload: PointsAdjustRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    customer = db.get(Customer, customer_id)
    if customer is None or customer.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ບໍ່ພົບຂໍ້ມູນລູກຄ້າ")

    new_balance = customer.loyalty_points + payload.delta
    if new_balance < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="ແຕ້ມສະສົມບໍ່ພຽງພໍສຳລັບການຫັກແຕ້ມ",
        )

    customer.loyalty_points = new_balance
    db.commit()
    db.refresh(customer)
    stats = _order_stats_by_phone(db, current_user.restaurant_id)
    return _serialize_customer(customer, stats)