import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import AuditLog, Branch, DeliveryAddress, RestaurantOrder, User
from app.routers.customers import Customer


class DeliveryAddressCreate(BaseModel):
    branch_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    order_id: uuid.UUID | None = None
    label: str | None = Field(default=None, max_length=100)
    recipient_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=50)
    address_line1: str = Field(min_length=1, max_length=300)
    address_line2: str | None = Field(default=None, max_length=300)
    village: str | None = Field(default=None, max_length=100)
    district: str | None = Field(default=None, max_length=100)
    province: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90, max_digits=9, decimal_places=6)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180, max_digits=9, decimal_places=6)
    delivery_instructions: str | None = None
    is_default: bool = False


router = APIRouter(prefix="/api/delivery-addresses", tags=["Delivery Addresses"])


@router.post("")
def create_delivery_address(
    payload: DeliveryAddressCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.manage")),
):
    if payload.customer_id is not None:
        customer = db.scalar(
            select(Customer).where(
                Customer.id == payload.customer_id,
                Customer.restaurant_id == current_user.restaurant_id,
            )
        )
        if customer is None:
            raise HTTPException(status_code=404, detail="Customer not found")

    branch_id = payload.branch_id
    if payload.order_id is not None:
        order = db.scalar(
            select(RestaurantOrder).where(
                RestaurantOrder.id == payload.order_id,
                RestaurantOrder.branch_id.in_(
                    select(Branch.id).where(Branch.restaurant_id == current_user.restaurant_id)
                ),
            )
            .with_for_update()
        )
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        allowed = {item.branch_id for item in current_user.user_branches}
        if allowed and order.branch_id not in allowed:
            raise HTTPException(status_code=403, detail="No branch access")
        branch_id = order.branch_id
        existing = db.scalar(select(DeliveryAddress).where(DeliveryAddress.order_id == order.id))
        if existing is not None:
            raise HTTPException(status_code=409, detail="Order already has a delivery address")

    if branch_id is not None:
        branch = db.scalar(
            select(Branch).where(
                Branch.id == branch_id,
                Branch.restaurant_id == current_user.restaurant_id,
            )
        )
        if branch is None:
            raise HTTPException(status_code=404, detail="Branch not found")
        allowed = {item.branch_id for item in current_user.user_branches}
        if allowed and branch.id not in allowed:
            raise HTTPException(status_code=403, detail="No branch access")

    address = DeliveryAddress(
        restaurant_id=current_user.restaurant_id,
        branch_id=branch_id,
        customer_id=payload.customer_id,
        order_id=payload.order_id,
        label=payload.label,
        recipient_name=payload.recipient_name,
        phone=payload.phone,
        address_line1=payload.address_line1,
        address_line2=payload.address_line2,
        village=payload.village,
        district=payload.district,
        province=payload.province,
        postal_code=payload.postal_code,
        latitude=payload.latitude,
        longitude=payload.longitude,
        delivery_instructions=payload.delivery_instructions,
        is_default=payload.is_default,
    )
    db.add(address)
    db.flush()
    db.add(
        AuditLog(
            restaurant_id=current_user.restaurant_id,
            actor_id=current_user.id,
            action="delivery_address.created",
            entity_type="delivery_address",
            entity_id=address.id,
            details={
                "customer_id": str(payload.customer_id) if payload.customer_id else None,
                "order_id": str(payload.order_id) if payload.order_id else None,
                "branch_id": str(branch_id) if branch_id else None,
            },
        )
    )
    db.commit()
    db.refresh(address)
    return address


@router.get("/customers/{customer_id}")
def list_customer_addresses(
    customer_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    customer = db.scalar(
        select(Customer).where(
            Customer.id == customer_id,
            Customer.restaurant_id == current_user.restaurant_id,
        )
    )
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    address_query = (
        select(DeliveryAddress)
        .where(
            DeliveryAddress.restaurant_id == current_user.restaurant_id,
            DeliveryAddress.customer_id == customer_id,
        )
        .order_by(DeliveryAddress.is_default.desc(), DeliveryAddress.created_at.desc())
    )
    allowed_branch_ids = {assignment.branch_id for assignment in current_user.user_branches}
    if allowed_branch_ids:
        address_query = address_query.where(DeliveryAddress.branch_id.in_(allowed_branch_ids))
    return db.scalars(address_query).all()
