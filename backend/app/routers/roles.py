import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, get_user_permission_codes, require_permission
from app.models import Permission, Role, RolePermission, User
from app.schemas import PermissionOut, RoleCreate, RoleOut, RoleUpdate

router = APIRouter(prefix="/api", tags=["Roles and Permissions"])


@router.get("/permissions", response_model=list[PermissionOut])
def list_permissions(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("roles.manage")),
):
    return db.scalars(select(Permission).order_by(Permission.name)).all()


@router.get("/roles", response_model=list[RoleOut])
def list_roles(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("roles.manage")),
):
    return db.scalars(select(Role).order_by(Role.name)).all()


@router.post("/roles", response_model=RoleOut, status_code=status.HTTP_201_CREATED)
def create_role(
    payload: RoleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("roles.manage")),
):
    if db.scalar(select(Role).where(Role.name == payload.name)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Role already exists")
    role = Role(name=payload.name)
    db.add(role)
    db.flush()
    for code in payload.permission_codes:
        permission = db.scalar(select(Permission).where(Permission.code == code))
        if permission is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown permission: {code}")
        if code not in get_user_permission_codes(current_user, db):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot grant permissions you do not have")
        db.add(RolePermission(role_id=role.id, permission_id=permission.id))
    db.commit()
    db.refresh(role)
    return role


@router.patch("/roles/{role_id}", response_model=RoleOut)
def update_role(
    role_id: uuid.UUID,
    payload: RoleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("roles.manage")),
):
    role = db.get(Role, role_id)
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found")
    if role.is_system:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="System roles cannot be modified")
    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates:
        duplicate = db.scalar(select(Role).where(Role.name == updates["name"], Role.id != role.id))
        if duplicate:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Role name already exists")
        role.name = updates["name"]
    if "permission_codes" in updates:
        db.query(RolePermission).filter(RolePermission.role_id == role.id).delete()
        db.flush()
        for code in updates["permission_codes"]:
            permission = db.scalar(select(Permission).where(Permission.code == code))
            if permission is None:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown permission: {code}")
            if code not in get_user_permission_codes(current_user, db):
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot grant permissions you do not have")
            db.add(RolePermission(role_id=role.id, permission_id=permission.id))
    db.commit()
    db.refresh(role)
    return role
