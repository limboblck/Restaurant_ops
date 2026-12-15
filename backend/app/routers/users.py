import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.dependencies import get_user_permission_codes, require_permission
from app.models import Branch, Permission, Role, RolePermission, User, UserBranch, UserRole
from app.schemas import UserCreate, UserOut, UserUpdate
from app.security import hash_password

router = APIRouter(prefix="/api/users", tags=["Users"])


def _user_load_options():
    return (
        selectinload(User.user_roles).selectinload(UserRole.role),
        selectinload(User.user_branches).selectinload(UserBranch.branch),
    )


def _get_user_loaded(db: Session, user_id: uuid.UUID) -> User | None:
    stmt = select(User).options(*_user_load_options()).where(User.id == user_id)
    return db.scalar(stmt)


@router.get("", response_model=list[UserOut])
def list_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users.manage")),
):
    query = select(User).options(*_user_load_options()).where(User.restaurant_id == current_user.restaurant_id)
    if current_user.user_branches:
        branch_ids = [item.branch_id for item in current_user.user_branches]
        query = query.join(UserBranch, UserBranch.user_id == User.id).where(UserBranch.branch_id.in_(branch_ids))
    return db.scalars(query.order_by(User.full_name)).unique().all()


@router.get("/{user_id}", response_model=UserOut)
def get_user(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users.manage")),
):
    user = _get_user_loaded(db, user_id)
    if user is None or user.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    ensure_user_in_scope(user, current_user)
    return user


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users.manage")),
):
    if payload.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Restaurant access denied")
    ensure_assignable_branches(payload.branch_ids, current_user)
    if db.scalar(select(User).where(User.email == str(payload.email))):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already exists")
    user = User(
        restaurant_id=payload.restaurant_id,
        full_name=payload.full_name,
        email=str(payload.email),
        phone=payload.phone,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.flush()
    for role_id in payload.role_ids:
        role = db.get(Role, role_id)
        if role is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role")
        ensure_assignable_role(role, current_user, db)
        db.add(UserRole(user_id=user.id, role_id=role_id))
    for branch_id in payload.branch_ids:
        branch = db.get(Branch, branch_id)
        if branch is None or branch.restaurant_id != current_user.restaurant_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid branch")
        db.add(UserBranch(user_id=user.id, branch_id=branch_id))
    db.commit()
    created = _get_user_loaded(db, user.id)
    return created or user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users.manage")),
):
    user = _get_user_loaded(db, user_id)
    if user is None or user.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    ensure_user_in_scope(user, current_user)
    for key in ("full_name", "phone", "is_active"):
        value = getattr(payload, key)
        if value is not None:
            setattr(user, key, value)
    if payload.role_ids is not None:
        db.query(UserRole).filter(UserRole.user_id == user.id).delete()
        db.flush()
        for role_id in payload.role_ids:
            role = db.get(Role, role_id)
            if role is None:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role")
            ensure_assignable_role(role, current_user, db)
            db.add(UserRole(user_id=user.id, role_id=role_id))
    if payload.branch_ids is not None:
        ensure_assignable_branches(payload.branch_ids, current_user)
        db.query(UserBranch).filter(UserBranch.user_id == user.id).delete()
        db.flush()
        for branch_id in payload.branch_ids:
            branch = db.get(Branch, branch_id)
            if branch is None or branch.restaurant_id != current_user.restaurant_id:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid branch")
            db.add(UserBranch(user_id=user.id, branch_id=branch_id))
    db.commit()
    updated = _get_user_loaded(db, user.id)
    return updated or user


def ensure_user_in_scope(user: User, current_user: User) -> None:
    allowed = {item.branch_id for item in current_user.user_branches}
    if allowed and not allowed.intersection(item.branch_id for item in user.user_branches):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")


def ensure_assignable_branches(branch_ids: list[uuid.UUID], current_user: User) -> None:
    allowed = {item.branch_id for item in current_user.user_branches}
    if allowed and not set(branch_ids).issubset(allowed):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Branch assignment outside authorized scope")


def ensure_assignable_role(role: Role, current_user: User, db: Session) -> None:
    role_codes = {
        row[0]
        for row in db.query(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .filter(RolePermission.role_id == role.id)
        .all()
    }
    if not role_codes.issubset(get_user_permission_codes(current_user, db)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot grant permissions you do not have")