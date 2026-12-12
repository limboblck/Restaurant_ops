import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, Numeric, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.types import Uuid

from app.database import Base, engine, get_db
from app.dependencies import get_current_user
from app.models import Permission, Restaurant, Role, RolePermission, User
from app.security import hash_password, verify_password


class RestaurantSetting(Base):
    __tablename__ = "restaurant_settings"

    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True
    )
    name_lo: Mapped[str] = mapped_column(String(200), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(320))
    address: Mapped[str | None] = mapped_column(Text)
    tax_id: Mapped[str | None] = mapped_column(String(100))
    currency_code: Mapped[str] = mapped_column(String(10), default="LAK", nullable=False)
    default_tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    default_service_charge: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    receipt_footer_lo: Mapped[str | None] = mapped_column(Text)
    receipt_footer_en: Mapped[str | None] = mapped_column(Text)
    auto_print_receipt: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


Base.metadata.create_all(bind=engine, tables=[RestaurantSetting.__table__])


# --- Schemas ---

class RestaurantSettingsOut(BaseModel):
    restaurant_id: uuid.UUID
    name_lo: str
    name_en: str | None
    phone: str | None
    email: str | None
    address: str | None
    tax_id: str | None
    currency_code: str
    default_tax_rate: Decimal
    default_service_charge: Decimal
    receipt_footer_lo: str | None
    receipt_footer_en: str | None
    auto_print_receipt: bool


class RestaurantSettingsUpdate(BaseModel):
    name_lo: str = Field(..., min_length=1, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=320)
    address: str | None = None
    tax_id: str | None = Field(default=None, max_length=100)
    currency_code: str = Field(default="LAK", max_length=10)
    default_tax_rate: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    default_service_charge: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    receipt_footer_lo: str | None = None
    receipt_footer_en: str | None = None
    auto_print_receipt: bool = False


class PermissionOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str | None = None


class RoleDetailOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    is_system: bool
    permission_codes: list[str]


class RoleCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=50)
    name: str = Field(..., min_length=1, max_length=120)
    permission_codes: list[str] = Field(default_factory=list)


class RoleUpdateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    permission_codes: list[str] = Field(default_factory=list)


class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=50)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6, max_length=128)


router = APIRouter(prefix="/api/settings", tags=["Settings"])


def _get_or_init_restaurant_settings(db: Session, restaurant_id: uuid.UUID) -> RestaurantSetting:
    setting = db.get(RestaurantSetting, restaurant_id)
    if setting is None:
        restaurant = db.get(Restaurant, restaurant_id)
        base_name = getattr(restaurant, "name", None) or "LAO POS Restaurant"
        setting = RestaurantSetting(
            restaurant_id=restaurant_id,
            name_lo=base_name,
            name_en="LAO POS Restaurant",
            currency_code="LAK",
            default_tax_rate=Decimal("0.00"),
            default_service_charge=Decimal("0.00"),
            receipt_footer_lo="ຂອບໃຈທີ່ໃຊ້ບໍລິການ!",
            receipt_footer_en="Thank you for dining with us!",
        )
        db.add(setting)
        db.commit()
        db.refresh(setting)
    return setting


@router.get("/restaurant", response_model=RestaurantSettingsOut)
def get_restaurant_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    setting = _get_or_init_restaurant_settings(db, current_user.restaurant_id)
    return setting


@router.put("/restaurant", response_model=RestaurantSettingsOut)
def update_restaurant_settings(
    payload: RestaurantSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    setting = _get_or_init_restaurant_settings(db, current_user.restaurant_id)
    setting.name_lo = payload.name_lo.strip()
    setting.name_en = payload.name_en.strip() if payload.name_en and payload.name_en.strip() else None
    setting.phone = payload.phone.strip() if payload.phone and payload.phone.strip() else None
    setting.email = payload.email.strip() if payload.email and payload.email.strip() else None
    setting.address = payload.address.strip() if payload.address and payload.address.strip() else None
    setting.tax_id = payload.tax_id.strip() if payload.tax_id and payload.tax_id.strip() else None
    setting.currency_code = payload.currency_code.strip().upper() or "LAK"
    setting.default_tax_rate = payload.default_tax_rate
    setting.default_service_charge = payload.default_service_charge
    setting.receipt_footer_lo = (
        payload.receipt_footer_lo.strip() if payload.receipt_footer_lo and payload.receipt_footer_lo.strip() else None
    )
    setting.receipt_footer_en = (
        payload.receipt_footer_en.strip() if payload.receipt_footer_en and payload.receipt_footer_en.strip() else None
    )
    setting.auto_print_receipt = payload.auto_print_receipt

    restaurant = db.get(Restaurant, current_user.restaurant_id)
    if restaurant is not None and hasattr(restaurant, "name"):
        restaurant.name = setting.name_lo

    db.commit()
    db.refresh(setting)
    return setting


# --- Roles & Permissions ---

@router.get("/permissions", response_model=list[PermissionOut])
def list_all_permissions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    perms = db.scalars(select(Permission).order_by(Permission.code)).all()
    return [
        PermissionOut(
            id=p.id,
            code=p.code,
            name=getattr(p, "name", None) or getattr(p, "description", None) or p.code,
        )
        for p in perms
    ]


@router.get("/roles", response_model=list[RoleDetailOut])
def list_roles_with_permissions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    roles = db.scalars(
        select(Role)
        .where(Role.restaurant_id == current_user.restaurant_id)
        .order_by(Role.name)
    ).all()

    result: list[RoleDetailOut] = []
    for role in roles:
        perm_codes = db.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role.id)
            .order_by(Permission.code)
        ).all()
        result.append(
            RoleDetailOut(
                id=role.id,
                code=role.code,
                name=role.name,
                is_system=bool(getattr(role, "is_system", False)),
                permission_codes=list(perm_codes),
            )
        )
    return result


@router.post("/roles", response_model=RoleDetailOut, status_code=status.HTTP_201_CREATED)
def create_role(
    payload: RoleCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    clean_code = payload.code.strip().lower().replace(" ", "_")
    dup = db.scalar(
        select(Role).where(
            Role.restaurant_id == current_user.restaurant_id,
            Role.code == clean_code,
        )
    )
    if dup:
        raise HTTPException(status_code=409, detail="ລະຫັດບົດບາດ (Role Code) ນີ້ມີໃນລະບົບແລ້ວ")

    role = Role(
        restaurant_id=current_user.restaurant_id,
        code=clean_code,
        name=payload.name.strip(),
    )
    if hasattr(role, "is_system"):
        role.is_system = False
    db.add(role)
    db.flush()

    if payload.permission_codes:
        perms = db.scalars(select(Permission).where(Permission.code.in_(payload.permission_codes))).all()
        for p in perms:
            db.add(RolePermission(role_id=role.id, permission_id=p.id))

    db.commit()
    db.refresh(role)
    return RoleDetailOut(
        id=role.id,
        code=role.code,
        name=role.name,
        is_system=False,
        permission_codes=sorted(set(payload.permission_codes)),
    )


@router.put("/roles/{role_id}", response_model=RoleDetailOut)
def update_role_permissions(
    role_id: uuid.UUID,
    payload: RoleUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    role = db.get(Role, role_id)
    if role is None or role.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=404, detail="ບໍ່ພົບຂໍ້ມູນບົດບາດ")

    role.name = payload.name.strip()

    existing_links = db.scalars(
        select(RolePermission).where(RolePermission.role_id == role.id)
    ).all()
    for link in existing_links:
        db.delete(link)
    db.flush()

    assigned_codes: list[str] = []
    if payload.permission_codes:
        perms = db.scalars(select(Permission).where(Permission.code.in_(payload.permission_codes))).all()
        for p in perms:
            db.add(RolePermission(role_id=role.id, permission_id=p.id))
            assigned_codes.append(p.code)

    db.commit()
    db.refresh(role)
    return RoleDetailOut(
        id=role.id,
        code=role.code,
        name=role.name,
        is_system=bool(getattr(role, "is_system", False)),
        permission_codes=sorted(assigned_codes),
    )


# --- User Profile & Password ---

@router.patch("/profile")
def update_my_profile(
    payload: ProfileUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    current_user.full_name = payload.full_name.strip()
    if hasattr(current_user, "phone"):
        current_user.phone = payload.phone.strip() if payload.phone and payload.phone.strip() else None
    db.commit()
    db.refresh(current_user)
    return {
        "id": str(current_user.id),
        "full_name": current_user.full_name,
        "email": current_user.email,
        "phone": getattr(current_user, "phone", None),
    }


@router.post("/change-password")
def change_my_password(
    payload: PasswordChangeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="ລະຫັດຜ່ານປັດຈຸບັນບໍ່ຖືກຕ້ອງ")

    current_user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"message": "ປ່ຽນລະຫັດຜ່ານສຳເລັດແລ້ວ"}