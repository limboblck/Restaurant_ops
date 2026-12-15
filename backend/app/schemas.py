import uuid
from datetime import datetime
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


class APIModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def normalize_names(model: APIModel, fields: tuple[str, ...]) -> APIModel:
    for field in fields:
        value = getattr(model, field)
        if value is not None:
            value = value.strip()
            if not value:
                raise ValueError(f"{field} cannot be blank")
            setattr(model, field, value)
    return model


class RestaurantCreate(APIModel):
    name: str = Field(min_length=1, max_length=200)
    name_lo: str | None = Field(default=None, max_length=200)


class RestaurantOut(APIModel):
    id: uuid.UUID
    name: str
    name_lo: str | None
    is_active: bool
    created_at: datetime


class BranchCreate(APIModel):
    restaurant_id: uuid.UUID
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=1, max_length=30)
    address: str | None = None
    phone: str | None = None
    cleaning_after_checkout: bool = False


class BranchUpdate(APIModel):
    name: str | None = Field(default=None, max_length=200)
    code: str | None = Field(default=None, max_length=30)
    address: str | None = None
    phone: str | None = None
    is_active: bool | None = None
    cleaning_after_checkout: bool | None = None

    @model_validator(mode="after")
    def reject_null_cleaning_setting(self):
        if "cleaning_after_checkout" in self.model_fields_set and self.cleaning_after_checkout is None:
            raise ValueError("cleaning_after_checkout cannot be null")
        return self


class BranchOut(APIModel):
    id: uuid.UUID
    restaurant_id: uuid.UUID
    name: str
    code: str
    address: str | None
    phone: str | None
    is_active: bool
    cleaning_after_checkout: bool


class PermissionOut(APIModel):
    id: uuid.UUID
    code: str
    name: str


class RoleCreate(APIModel):
    name: str = Field(min_length=1, max_length=100)
    permission_codes: list[str] = Field(default_factory=list)


class RoleUpdate(APIModel):
    name: str | None = Field(default=None, max_length=100)
    permission_codes: list[str] | None = None


class RoleOut(APIModel):
    id: uuid.UUID
    name: str
    is_system: bool


class UserCreate(APIModel):
    restaurant_id: uuid.UUID
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    phone: str | None = None
    password: str = Field(min_length=8, max_length=128)
    role_ids: list[uuid.UUID] = Field(default_factory=list)
    branch_ids: list[uuid.UUID] = Field(default_factory=list)


class UserUpdate(APIModel):
    full_name: str | None = Field(default=None, max_length=200)
    phone: str | None = None
    is_active: bool | None = None
    role_ids: list[uuid.UUID] | None = None
    branch_ids: list[uuid.UUID] | None = None


class UserOut(APIModel):
    id: uuid.UUID
    restaurant_id: uuid.UUID
    full_name: str
    email: str
    phone: str | None
    is_active: bool
    roles: list[RoleOut] = Field(default_factory=list)
    branches: list[BranchOut] = Field(default_factory=list)


class LoginRequest(APIModel):
    email: EmailStr
    password: str


class TokenOut(APIModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class MenuCategoryCreate(APIModel):
    name_lo: str = Field(min_length=1, max_length=200)
    name_en: str = Field(min_length=1, max_length=200)
    description_lo: str | None = Field(default=None, max_length=5000)
    description_en: str | None = Field(default=None, max_length=5000)
    sort_order: int = Field(default=0, ge=0, le=10000)
    is_active: bool = True

    @model_validator(mode="after")
    def normalize_category_names(self):
        return normalize_names(self, ("name_lo", "name_en"))


class MenuCategoryUpdate(APIModel):
    name_lo: str | None = Field(default=None, min_length=1, max_length=200)
    name_en: str | None = Field(default=None, min_length=1, max_length=200)
    description_lo: str | None = Field(default=None, max_length=5000)
    description_en: str | None = Field(default=None, max_length=5000)
    sort_order: int | None = Field(default=None, ge=0, le=10000)
    is_active: bool | None = None

    @model_validator(mode="after")
    def reject_null_required_fields(self):
        for field in ("name_lo", "name_en", "sort_order", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return normalize_names(self, ("name_lo", "name_en"))


class MenuCategoryOut(APIModel):
    id: uuid.UUID
    restaurant_id: uuid.UUID
    name_lo: str
    name_en: str
    description_lo: str | None
    description_en: str | None
    sort_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class MenuContextOut(APIModel):
    can_manage_menu: bool
    can_manage_catalog: bool
    branch_scoped: bool


class MenuModifierOptionCreate(APIModel):
    name_lo: str = Field(min_length=1, max_length=200)
    name_en: str = Field(min_length=1, max_length=200)
    price_delta: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2)
    is_available: bool = True

    @model_validator(mode="after")
    def normalize_option_names(self):
        return normalize_names(self, ("name_lo", "name_en"))


class MenuModifierOptionUpdate(APIModel):
    name_lo: str | None = Field(default=None, min_length=1, max_length=200)
    name_en: str | None = Field(default=None, min_length=1, max_length=200)
    price_delta: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    is_available: bool | None = None

    @model_validator(mode="after")
    def reject_null_required_fields(self):
        for field in ("name_lo", "name_en", "price_delta", "is_available"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return normalize_names(self, ("name_lo", "name_en"))


class MenuModifierOptionOut(APIModel):
    id: uuid.UUID
    group_id: uuid.UUID
    name_lo: str
    name_en: str
    price_delta: Decimal
    is_available: bool


class MenuModifierGroupCreate(APIModel):
    name_lo: str = Field(min_length=1, max_length=200)
    name_en: str = Field(min_length=1, max_length=200)
    min_selection: int = Field(default=0, ge=0, le=50)
    max_selection: int = Field(default=1, ge=1, le=50)
    is_active: bool = True

    @model_validator(mode="after")
    def validate_selection_bounds(self):
        if self.min_selection > self.max_selection:
            raise ValueError("min_selection cannot exceed max_selection")
        return normalize_names(self, ("name_lo", "name_en"))


class MenuModifierGroupUpdate(APIModel):
    name_lo: str | None = Field(default=None, min_length=1, max_length=200)
    name_en: str | None = Field(default=None, min_length=1, max_length=200)
    min_selection: int | None = Field(default=None, ge=0, le=50)
    max_selection: int | None = Field(default=None, ge=1, le=50)
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_selection_bounds(self):
        for field in ("name_lo", "name_en", "min_selection", "max_selection", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if self.min_selection is not None and self.max_selection is not None:
            if self.min_selection > self.max_selection:
                raise ValueError("min_selection cannot exceed max_selection")
        return normalize_names(self, ("name_lo", "name_en"))


class MenuModifierGroupOut(APIModel):
    id: uuid.UUID
    restaurant_id: uuid.UUID
    name_lo: str
    name_en: str
    min_selection: int
    max_selection: int
    is_active: bool
    options: list[MenuModifierOptionOut] = Field(default_factory=list)


class MenuItemBranchOut(APIModel):
    branch_id: uuid.UUID
    price_override: Decimal | None
    is_available: bool | None


class MenuItemCreate(APIModel):
    category_id: uuid.UUID
    name_lo: str = Field(min_length=1, max_length=200)
    name_en: str = Field(min_length=1, max_length=200)
    description_lo: str | None = Field(default=None, max_length=5000)
    description_en: str | None = Field(default=None, max_length=5000)
    price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    is_available: bool = True
    modifier_group_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def normalize_item_names(self):
        return normalize_names(self, ("name_lo", "name_en"))


class MenuItemUpdate(APIModel):
    category_id: uuid.UUID | None = None
    name_lo: str | None = Field(default=None, min_length=1, max_length=200)
    name_en: str | None = Field(default=None, min_length=1, max_length=200)
    description_lo: str | None = Field(default=None, max_length=5000)
    description_en: str | None = Field(default=None, max_length=5000)
    price: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    is_available: bool | None = None
    modifier_group_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def reject_null_required_fields(self):
        for field in ("category_id", "name_lo", "name_en", "price", "is_available"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return normalize_names(self, ("name_lo", "name_en"))


class MenuItemOut(APIModel):
    id: uuid.UUID
    restaurant_id: uuid.UUID
    category_id: uuid.UUID
    name_lo: str
    name_en: str
    description_lo: str | None
    description_en: str | None
    image_url: str | None
    price: Decimal
    is_available: bool
    branch_overrides: list[MenuItemBranchOut] = Field(default_factory=list)
    modifier_groups: list[MenuModifierGroupOut] = Field(default_factory=list)
    active_branch_id: uuid.UUID | None = None
    effective_price: Decimal | None = None
    effective_available: bool | None = None
    created_at: datetime
    updated_at: datetime


class MenuItemBranchUpdate(APIModel):
    price_override: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    is_available: bool | None = None

    @model_validator(mode="after")
    def require_override_value(self):
        if not self.model_fields_set:
            raise ValueError("Set a branch price or availability override")
        return self


class MenuItemBranchOutWithEffective(MenuItemBranchOut):
    menu_item_id: uuid.UUID
    effective_price: Decimal
    effective_available: bool


class DiningTableStatus(str, Enum):
    AVAILABLE = "available"
    OCCUPIED = "occupied"
    RESERVED = "reserved"
    CLEANING = "cleaning"


class TableAreaCreate(APIModel):
    branch_id: uuid.UUID
    floor_name_lo: str = Field(min_length=1, max_length=100)
    floor_name_en: str = Field(min_length=1, max_length=100)
    name_lo: str = Field(min_length=1, max_length=100)
    name_en: str = Field(min_length=1, max_length=100)
    sort_order: int = Field(default=0, ge=0, le=10000)

    @model_validator(mode="after")
    def normalize_area_names(self):
        return normalize_names(
            self,
            ("floor_name_lo", "floor_name_en", "name_lo", "name_en"),
        )


class TableAreaUpdate(APIModel):
    floor_name_lo: str | None = Field(default=None, min_length=1, max_length=100)
    floor_name_en: str | None = Field(default=None, min_length=1, max_length=100)
    name_lo: str | None = Field(default=None, min_length=1, max_length=100)
    name_en: str | None = Field(default=None, min_length=1, max_length=100)
    sort_order: int | None = Field(default=None, ge=0, le=10000)
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_area_update(self):
        for field in ("floor_name_lo", "floor_name_en", "name_lo", "name_en", "sort_order", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return normalize_names(
            self,
            ("floor_name_lo", "floor_name_en", "name_lo", "name_en"),
        )


class TableAreaOut(APIModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    floor_name_lo: str
    floor_name_en: str
    name_lo: str
    name_en: str
    sort_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class DiningTableCreate(APIModel):
    branch_id: uuid.UUID
    area_id: uuid.UUID
    table_number: str = Field(min_length=1, max_length=30)
    capacity: int = Field(ge=1, le=50)

    @model_validator(mode="after")
    def normalize_table_number(self):
        self.table_number = self.table_number.strip().upper()
        if not self.table_number:
            raise ValueError("table_number cannot be blank")
        return self


class DiningTableUpdate(APIModel):
    area_id: uuid.UUID | None = None
    table_number: str | None = Field(default=None, min_length=1, max_length=30)
    capacity: int | None = Field(default=None, ge=1, le=50)
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_table_update(self):
        for field in ("area_id", "table_number", "capacity", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if self.table_number is not None:
            self.table_number = self.table_number.strip().upper()
            if not self.table_number:
                raise ValueError("table_number cannot be blank")
        return self


class DiningTableStatusUpdate(APIModel):
    status: DiningTableStatus
    reason: str | None = Field(default=None, max_length=500)


class DiningTableSessionOpen(APIModel):
    customer_name: str | None = Field(default=None, max_length=200)
    customer_phone: str | None = Field(default=None, max_length=50)
    party_size: int = Field(ge=1, le=50)


class DiningTableSessionTransfer(APIModel):
    target_table_id: uuid.UUID


class DiningTableSessionOut(APIModel):
    id: uuid.UUID
    table_id: uuid.UUID
    customer_name: str | None
    customer_phone: str | None
    party_size: int
    opened_at: datetime
    closed_at: datetime | None
    active_order: dict | None = None


class DiningTableOut(APIModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    area_id: uuid.UUID
    table_number: str
    capacity: int
    status: DiningTableStatus
    is_active: bool
    area: TableAreaOut
    active_session: DiningTableSessionOut | None = None
    created_at: datetime
    updated_at: datetime


class DiningTableBranchSettingsUpdate(APIModel):
    cleaning_after_checkout: bool


class DiningTableStatusHistoryOut(APIModel):
    id: uuid.UUID
    table_id: uuid.UUID
    session_id: uuid.UUID | None
    from_status: DiningTableStatus | None
    to_status: DiningTableStatus
    reason: str | None
    changed_by: uuid.UUID
    created_at: datetime


class DiningTableSessionHistoryOut(APIModel):
    id: uuid.UUID
    session_id: uuid.UUID
    action: str
    from_table_id: uuid.UUID | None
    to_table_id: uuid.UUID | None
    actor_id: uuid.UUID
    details: dict
    created_at: datetime


class TableBranchOut(APIModel):
    id: uuid.UUID
    name: str
    code: str
    cleaning_after_checkout: bool


class TableManagementContextOut(APIModel):
    can_manage: bool
    branch_scoped: bool


class OrderType(str, Enum):
    DINE_IN = "dine_in"
    TAKEAWAY = "takeaway"
    DELIVERY = "delivery"


class OrderStatus(str, Enum):
    DRAFT = "draft"
    CONFIRMED = "confirmed"
    SENT_TO_KITCHEN = "sent_to_kitchen"
    PREPARING = "preparing"
    READY = "ready"
    SERVED = "served"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class PaymentStatus(str, Enum):
    UNPAID = "unpaid"
    PARTIALLY_PAID = "partially_paid"
    PAID = "paid"
    REFUNDED = "refunded"
    PARTIALLY_REFUNDED = "partially_refunded"


class OrderContextOut(APIModel):
    can_manage: bool
    branch_scoped: bool


class OrderBranchOut(APIModel):
    id: uuid.UUID
    name: str
    code: str
    tax_rate: Decimal
    service_charge_rate: Decimal


class OrderSettingsUpdate(APIModel):
    tax_rate: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    service_charge_rate: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)


class OrderModifierInput(APIModel):
    modifier_option_id: uuid.UUID
    quantity: int = Field(default=1, ge=1, le=20)


class OrderItemInput(APIModel):
    order_item_id: uuid.UUID | None = None
    menu_item_id: uuid.UUID
    quantity: int = Field(ge=1, le=999)
    modifier_options: list[OrderModifierInput] = Field(default_factory=list, max_length=100)
    notes: str | None = Field(default=None, max_length=2000)
    item_discount_amount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2)

    @model_validator(mode="after")
    def reject_duplicate_modifiers(self):
        modifier_ids = [entry.modifier_option_id for entry in self.modifier_options]
        if len(modifier_ids) != len(set(modifier_ids)):
            raise ValueError("A modifier option may only be selected once per order item")
        if self.notes is not None:
            self.notes = self.notes.strip() or None
        return self


class OrderCreate(APIModel):
    branch_id: uuid.UUID
    order_type: OrderType
    table_id: uuid.UUID | None = None
    table_session_id: uuid.UUID | None = None
    party_size: int | None = Field(default=None, ge=1, le=50)
    customer_name: str | None = Field(default=None, max_length=200)
    customer_phone: str | None = Field(default=None, max_length=50)
    pickup_notes: str | None = Field(default=None, max_length=2000)
    delivery_address: str | None = Field(default=None, max_length=2000)
    delivery_instructions: str | None = Field(default=None, max_length=2000)
    delivery_fee: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2)
    order_discount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2)
    items: list[OrderItemInput] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_order_type_details(self):
        self.customer_name = self.customer_name.strip() if self.customer_name else None
        self.customer_phone = self.customer_phone.strip() if self.customer_phone else None
        for field in ("pickup_notes", "delivery_address", "delivery_instructions"):
            value = getattr(self, field)
            if value is not None:
                setattr(self, field, value.strip() or None)
        if self.order_type == OrderType.DINE_IN:
            if self.table_id is None:
                raise ValueError("A table is required for dine-in orders")
            if self.delivery_fee != 0 or self.delivery_address or self.delivery_instructions:
                raise ValueError("Delivery details are only valid for delivery orders")
        else:
            if self.table_id is not None or self.table_session_id is not None or self.party_size is not None:
                raise ValueError("Table details are only valid for dine-in orders")
        if self.order_type == OrderType.TAKEAWAY and self.delivery_fee != 0:
            raise ValueError("Delivery fee is only valid for delivery orders")
        if self.order_type == OrderType.DELIVERY:
            if not self.customer_name or not self.customer_phone or not self.delivery_address:
                raise ValueError("Delivery requires customer name, phone, and address")
        elif self.delivery_address or self.delivery_instructions:
            raise ValueError("Delivery details are only valid for delivery orders")
        if self.pickup_notes and self.order_type != OrderType.TAKEAWAY:
            raise ValueError("Pickup notes are only valid for takeaway orders")
        return self


class OrderUpdate(APIModel):
    party_size: int | None = Field(default=None, ge=1, le=50)
    customer_name: str | None = Field(default=None, max_length=200)
    customer_phone: str | None = Field(default=None, max_length=50)
    pickup_notes: str | None = Field(default=None, max_length=2000)
    delivery_address: str | None = Field(default=None, max_length=2000)
    delivery_instructions: str | None = Field(default=None, max_length=2000)
    delivery_fee: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    order_discount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    items: list[OrderItemInput] | None = Field(default=None, min_length=1, max_length=100)
    edit_reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def reject_null_values(self):
        for field in ("delivery_fee", "order_discount", "items"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if self.customer_name is not None:
            self.customer_name = self.customer_name.strip() or None
        if self.customer_phone is not None:
            self.customer_phone = self.customer_phone.strip() or None
        for field in ("pickup_notes", "delivery_address", "delivery_instructions"):
            value = getattr(self, field)
            if value is not None:
                setattr(self, field, value.strip() or None)
        return self


class OrderHoldUpdate(APIModel):
    reason: str | None = Field(default=None, max_length=500)


class OrderCancelInput(APIModel):
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def normalize_reason(self):
        self.reason = self.reason.strip()
        if not self.reason:
            raise ValueError("Cancellation reason is required")
        return self


class OrderStatusUpdate(APIModel):
    status: OrderStatus
    reason: str | None = Field(default=None, max_length=500)


class OrderItemModifierOut(APIModel):
    id: uuid.UUID
    modifier_option_id: uuid.UUID | None
    group_name_lo_snapshot: str
    group_name_en_snapshot: str
    name_lo_snapshot: str
    name_en_snapshot: str
    unit_price: Decimal
    quantity: int


class OrderItemOut(APIModel):
    id: uuid.UUID
    menu_item_id: uuid.UUID
    replaces_item_id: uuid.UUID | None
    name_lo_snapshot: str
    name_en_snapshot: str
    image_url_snapshot: str | None
    unit_price: Decimal
    quantity: int
    notes: str | None
    line_subtotal: Decimal
    item_discount_amount: Decimal
    is_active: bool
    kitchen_submitted_at: datetime | None
    kitchen_voided_at: datetime | None
    modifiers: list[OrderItemModifierOut] = Field(default_factory=list)


class OrderAdjustmentOut(APIModel):
    id: uuid.UUID
    order_item_id: uuid.UUID | None
    revision_number: int
    kind: str
    amount: Decimal
    rate: Decimal | None
    description: str
    is_current: bool
    details: dict
    created_at: datetime


class OrderStatusHistoryOut(APIModel):
    id: uuid.UUID
    from_status: OrderStatus | None
    to_status: OrderStatus
    reason: str | None
    changed_by: uuid.UUID
    created_at: datetime


class OrderEditHistoryOut(APIModel):
    id: uuid.UUID
    revision_number: int
    reason: str | None
    before_snapshot: dict
    after_snapshot: dict
    changed_by: uuid.UUID
    created_at: datetime


class OrderOut(APIModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    table_session_id: uuid.UUID | None
    order_number: str
    order_type: OrderType
    status: OrderStatus
    payment_status: PaymentStatus
    is_held: bool
    revision_number: int
    currency: str
    customer_name: str | None
    customer_phone: str | None
    pickup_notes: str | None
    delivery_address: str | None
    delivery_instructions: str | None
    subtotal: Decimal
    item_discount_total: Decimal
    order_discount: Decimal
    service_charge_rate: Decimal
    service_charge: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    delivery_fee: Decimal
    grand_total: Decimal
    submitted_at: datetime | None
    cancelled_at: datetime | None
    cancellation_reason: str | None
    created_by: uuid.UUID
    updated_by: uuid.UUID
    created_at: datetime
    updated_at: datetime
    items: list[OrderItemOut] = Field(default_factory=list)
    adjustments: list[OrderAdjustmentOut] = Field(default_factory=list)
    status_history: list[OrderStatusHistoryOut] = Field(default_factory=list)


class KitchenStationCreate(APIModel):
    branch_id: uuid.UUID
    name_lo: str = Field(min_length=1, max_length=100)
    name_en: str = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def normalize_names(self):
        return normalize_names(self, ("name_lo", "name_en"))


class KitchenStationUpdate(APIModel):
    name_lo: str | None = Field(default=None, min_length=1, max_length=100)
    name_en: str | None = Field(default=None, min_length=1, max_length=100)
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_changes(self):
        if not self.model_fields_set:
            raise ValueError("At least one station field is required")
        for field in ("name_lo", "name_en"):
            if field in self.model_fields_set:
                value = getattr(self, field)
                if value is None or not value.strip():
                    raise ValueError(f"{field} cannot be blank")
                setattr(self, field, value.strip())
        if "is_active" in self.model_fields_set and self.is_active is None:
            raise ValueError("is_active cannot be null")
        return self


class KitchenStationOut(APIModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    name_lo: str
    name_en: str
    is_active: bool


class MenuItemStationUpdate(APIModel):
    branch_id: uuid.UUID
    station_id: uuid.UUID | None


class KitchenCategoryStationUpdate(APIModel):
    station_id: uuid.UUID | None


class KitchenStatus(str, Enum):
    PENDING = "pending"
    ACKNOWLEDGED = "acknowledged"
    PREPARING = "preparing"
    READY = "ready"
    SERVED = "served"
    CANCELLED = "cancelled"


class KitchenStatusUpdate(APIModel):
    status: KitchenStatus
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def normalize_reason(self):
        if self.reason is not None:
            self.reason = self.reason.strip() or None
        if self.status == KitchenStatus.CANCELLED and not self.reason:
            raise ValueError("A cancellation reason is required")
        return self


class KitchenBranchSettingsUpdate(APIModel):
    delay_threshold_minutes: int = Field(ge=1, le=240)


class KitchenBranchOut(APIModel):
    id: uuid.UUID
    name: str
    code: str
    kitchen_delay_threshold_minutes: int


class KitchenContextOut(APIModel):
    branches: list[KitchenBranchOut] = Field(default_factory=list)
    can_manage: bool


class KitchenStatusHistoryOut(APIModel):
    id: uuid.UUID
    from_status: str | None
    to_status: str
    reason: str | None
    changed_by: uuid.UUID
    created_at: datetime


class KitchenTicketItemOut(APIModel):
    id: uuid.UUID
    order_item_id: uuid.UUID
    action: str
    status: str = "pending"
    action_reason: str | None = None
    name_lo_snapshot: str
    name_en_snapshot: str
    quantity: int
    notes: str | None
    created_at: datetime


class KitchenTicketOut(APIModel):
    id: uuid.UUID
    order_id: uuid.UUID
    station_id: uuid.UUID | None
    submission_number: int
    submitted_by: uuid.UUID
    created_at: datetime
    status: str = "pending"
    items: list[KitchenTicketItemOut] = Field(default_factory=list)


class KitchenTicketModifierOut(APIModel):
    group_name_lo_snapshot: str
    group_name_en_snapshot: str
    name_lo_snapshot: str
    name_en_snapshot: str
    unit_price: Decimal
    quantity: int


class KitchenTicketItemDisplayOut(APIModel):
    id: uuid.UUID
    order_item_id: uuid.UUID
    action: str
    status: str
    action_reason: str | None
    name_lo_snapshot: str
    name_en_snapshot: str
    quantity: int
    notes: str | None
    created_at: datetime
    modifiers: list[KitchenTicketModifierOut] = Field(default_factory=list)
    status_history: list[KitchenStatusHistoryOut] = Field(default_factory=list)


class KitchenTicketDisplayOut(APIModel):
    id: uuid.UUID
    order_id: uuid.UUID
    order_number: str
    order_type: str
    branch_id: uuid.UUID
    branch_name: str
    table_number: str | None
    station_id: uuid.UUID | None
    station_name_lo: str | None
    station_name_en: str | None
    submission_number: int
    status: str
    submitted_at: datetime
    elapsed_seconds: int
    items: list[KitchenTicketItemDisplayOut] = Field(default_factory=list)
    status_history: list[KitchenStatusHistoryOut] = Field(default_factory=list)


class KitchenNotificationOut(APIModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    order_id: uuid.UUID | None
    ticket_id: uuid.UUID | None
    ticket_item_id: uuid.UUID | None
    kind: str
    message: str
    details: dict
    created_at: datetime
    read_at: datetime | None


class KitchenStationUserOut(APIModel):
    id: uuid.UUID
    full_name: str
    email: str


class KitchenRouteAssignmentOut(APIModel):
    id: uuid.UUID
    name_lo: str
    name_en: str


class KitchenStationRoutingOut(APIModel):
    categories: list[KitchenRouteAssignmentOut] = Field(default_factory=list)
    menu_items: list[KitchenRouteAssignmentOut] = Field(default_factory=list)


class PaymentMethod(str, Enum):
    CASH = "CASH"
    QR_TRANSFER = "QR_TRANSFER"
    CARD = "CARD"


class OrderPaymentCreate(BaseModel):
    payment_method: PaymentMethod
    amount_received: Decimal = Field(ge=0)
    reference_no: str | None = Field(default=None, max_length=100)
    close_table_session: bool = True


class OrderPaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    order_number: str
    payment_method: PaymentMethod
    amount_due: Decimal
    amount_received: Decimal
    change_amount: Decimal
    reference_no: str | None
    paid_at: datetime


class BillSplitLine(APIModel):
    order_item_id: uuid.UUID
    quantity: int = Field(ge=1)


class BillSplitCreate(APIModel):
    bills: list[list[BillSplitLine]] = Field(min_length=1, max_length=20)


class BillMergeCreate(APIModel):
    target_bill_id: uuid.UUID
    source_bill_ids: list[uuid.UUID] = Field(min_length=1, max_length=20)


class DiningTableSessionMerge(APIModel):
    target_session_id: uuid.UUID

class SalesPeriodType(str, Enum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"


class SalesBreakdownPoint(BaseModel):
    label: str
    order_count: int
    total_sales: Decimal


class SalesPaymentMethodSummary(BaseModel):
    payment_method: str
    count: int
    total_amount: Decimal


class SalesTopItemSummary(BaseModel):
    menu_item_id: uuid.UUID
    name_lo: str
    name_en: str
    quantity_sold: int
    total_revenue: Decimal


class SalesCashierSummary(BaseModel):
    cashier_id: uuid.UUID
    cashier_name: str
    payment_count: int
    order_count: int
    total_amount: Decimal


class SalesRefundSummary(BaseModel):
    count: int = 0
    total_amount: Decimal = Decimal("0.00")


class SalesCashShiftSummary(BaseModel):
    shift_id: uuid.UUID
    shift_number: str
    status: str
    opened_by_name: str
    closed_by_name: str | None = None
    opened_at: datetime
    closed_at: datetime | None = None
    opening_cash: Decimal
    expected_cash: Decimal | None = None
    counted_cash: Decimal | None = None
    variance_cash: Decimal | None = None


class ReportCashierOption(BaseModel):
    id: uuid.UUID
    name: str


class ReportCategoryOption(BaseModel):
    id: uuid.UUID
    name_lo: str
    name_en: str


class ReportMenuItemOption(BaseModel):
    id: uuid.UUID
    category_id: uuid.UUID
    name_lo: str
    name_en: str


class SalesReportOptionsOut(BaseModel):
    cashiers: list[ReportCashierOption] = Field(default_factory=list)
    categories: list[ReportCategoryOption] = Field(default_factory=list)
    menu_items: list[ReportMenuItemOption] = Field(default_factory=list)


class SalesReportOut(BaseModel):
    period: SalesPeriodType
    date_label: str
    total_orders: int
    gross_sales: Decimal
    total_discount: Decimal
    total_service_charge: Decimal
    total_tax: Decimal
    total_delivery_fee: Decimal
    net_sales: Decimal
    average_order_value: Decimal
    by_payment_method: list[SalesPaymentMethodSummary] = Field(default_factory=list)
    by_order_type: dict[str, Decimal] = Field(default_factory=dict)
    trend: list[SalesBreakdownPoint] = Field(default_factory=list)
    top_items: list[SalesTopItemSummary] = Field(default_factory=list)
    by_cashier: list[SalesCashierSummary] = Field(default_factory=list)
    refund_summary: SalesRefundSummary = Field(default_factory=SalesRefundSummary)
    cash_shifts: list[SalesCashShiftSummary] = Field(default_factory=list)


class ProfitLossReportOut(BaseModel):
    period: SalesPeriodType
    date_label: str
    paid_order_count: int
    gross_sales: Decimal
    discounts: Decimal
    refunds: Decimal
    refunded_tax: Decimal
    service_charge: Decimal
    delivery_fee: Decimal
    tax_collected: Decimal
    recognized_revenue: Decimal
    cost_of_goods_sold: Decimal
    gross_profit: Decimal
    unpriced_ingredient_count: int
    orders_missing_stock_snapshot: int
    cogs_complete: bool

