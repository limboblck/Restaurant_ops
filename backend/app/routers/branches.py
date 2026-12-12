import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, require_permission
from app.models import Branch, User
from app.schemas import BranchCreate, BranchOut, BranchUpdate

router = APIRouter(prefix="/api/branches", tags=["Branches"])


@router.get("", response_model=list[BranchOut])
def list_branches(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("branches.view")),
):
    if current_user.user_branches:
        ids = [assignment.branch_id for assignment in current_user.user_branches]
        return db.scalars(
            select(Branch)
            .where(Branch.id.in_(ids), Branch.restaurant_id == current_user.restaurant_id)
            .order_by(Branch.name)
        ).all()
    return db.scalars(
        select(Branch).where(Branch.restaurant_id == current_user.restaurant_id).order_by(Branch.name)
    ).all()


@router.get("/{branch_id}", response_model=BranchOut)
def get_branch(
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("branches.view")),
):
    branch = db.get(Branch, branch_id)
    if branch is None or branch.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    if current_user.user_branches and branch_id not in {item.branch_id for item in current_user.user_branches}:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    return branch


@router.post("", response_model=BranchOut, status_code=status.HTTP_201_CREATED)
def create_branch(
    payload: BranchCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("branches.manage")),
):
    if current_user.user_branches:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Branch scope does not allow creating branches")
    if payload.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Restaurant access denied")
    if db.scalar(select(Branch).where(Branch.restaurant_id == payload.restaurant_id, Branch.code == payload.code)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Branch code already exists")
    branch = Branch(**payload.model_dump())
    db.add(branch)
    db.commit()
    db.refresh(branch)
    return branch


@router.patch("/{branch_id}", response_model=BranchOut)
def update_branch(
    branch_id: uuid.UUID,
    payload: BranchUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("branches.manage")),
):
    branch = db.get(Branch, branch_id)
    if branch is None or branch.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    if current_user.user_branches and branch_id not in {item.branch_id for item in current_user.user_branches}:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    updates = payload.model_dump(exclude_unset=True)
    if "code" in updates:
        duplicate = db.scalar(
            select(Branch).where(
                Branch.restaurant_id == branch.restaurant_id,
                Branch.code == updates["code"],
                Branch.id != branch.id,
            )
        )
        if duplicate:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Branch code already exists")
    for key, value in updates.items():
        setattr(branch, key, value)
    db.commit()
    db.refresh(branch)
    return branch
