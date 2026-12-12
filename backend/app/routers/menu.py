import io
import uuid
import warnings
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_user_permission_codes, require_permission
from app.models import (
    AuditLog,
    Branch,
    MenuCategory,
    MenuItem,
    MenuItemBranch,
    MenuModifierGroup,
    MenuModifierOption,
    OrderItem,
    User,
)
from app.schemas import (
    BranchOut,
    MenuCategoryCreate,
    MenuCategoryOut,
    MenuCategoryUpdate,
    MenuContextOut,
    MenuItemBranchOutWithEffective,
    MenuItemBranchUpdate,
    MenuItemCreate,
    MenuItemOut,
    MenuItemUpdate,
    MenuModifierGroupCreate,
    MenuModifierGroupOut,
    MenuModifierGroupUpdate,
    MenuModifierOptionCreate,
    MenuModifierOptionOut,
    MenuModifierOptionUpdate,
)

router = APIRouter(prefix="/api/menu", tags=["Menu"])

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
UPLOAD_ROOT = Path(__file__).resolve().parents[2] / "uploads"
MENU_IMAGE_DIR = UPLOAD_ROOT / "menu"
MENU_IMAGE_DIR.mkdir(parents=True, exist_ok=True)


def audit(
    db: Session,
    user: User,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID,
    details: dict,
) -> None:
    db.add(
        AuditLog(
            restaurant_id=user.restaurant_id,
            actor_id=user.id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
        )
    )


def get_category(db: Session, category_id: uuid.UUID, user: User) -> MenuCategory:
    category = db.scalar(
        select(MenuCategory).where(
            MenuCategory.id == category_id,
            MenuCategory.restaurant_id == user.restaurant_id,
        )
    )
    if category is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Menu category not found")
    return category


def get_item(db: Session, item_id: uuid.UUID, user: User) -> MenuItem:
    item = db.scalar(
        select(MenuItem).where(MenuItem.id == item_id, MenuItem.restaurant_id == user.restaurant_id)
    )
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Menu item not found")
    return item


def get_modifier_group(db: Session, group_id: uuid.UUID, user: User) -> MenuModifierGroup:
    group = db.scalar(
        select(MenuModifierGroup).where(
            MenuModifierGroup.id == group_id,
            MenuModifierGroup.restaurant_id == user.restaurant_id,
        )
    )
    if group is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Modifier group not found")
    return group


def get_branch(db: Session, branch_id: uuid.UUID, user: User, *, require_active: bool = False) -> Branch:
    branch = db.scalar(
        select(Branch).where(Branch.id == branch_id, Branch.restaurant_id == user.restaurant_id)
    )
    allowed_branch_ids = {assignment.branch_id for assignment in user.user_branches}
    if branch is None or (allowed_branch_ids and branch_id not in allowed_branch_ids):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    if require_active and not branch.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Branch is inactive")
    return branch


def require_restaurant_menu_scope(user: User) -> None:
    if user.user_branches:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Restaurant-wide menu changes require unscoped access",
        )


def sync_modifier_groups(
    db: Session, item: MenuItem, group_ids: list[uuid.UUID], user: User
) -> None:
    unique_ids = set(group_ids)
    groups = db.scalars(
        select(MenuModifierGroup).where(
            MenuModifierGroup.id.in_(unique_ids),
            MenuModifierGroup.restaurant_id == user.restaurant_id,
            MenuModifierGroup.is_active.is_(True),
        )
    ).all() if unique_ids else []
    if len(groups) != len(unique_ids):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or inactive modifier group")
    item.modifier_groups = list(groups)


def serialize_item(
    item: MenuItem,
    branch_id: uuid.UUID | None = None,
    visible_branch_ids: set[uuid.UUID] | None = None,
) -> MenuItemOut:
    result = MenuItemOut.model_validate(item)
    if visible_branch_ids is not None:
        result = result.model_copy(update={
            "branch_overrides": [
                override for override in result.branch_overrides if override.branch_id in visible_branch_ids
            ],
        })
    if branch_id is None:
        return result.model_copy(update={
            "effective_price": item.price,
            "effective_available": item.is_available,
        })
    override = next((entry for entry in item.branch_overrides if entry.branch_id == branch_id), None)
    return result.model_copy(update={
        "active_branch_id": branch_id,
        "effective_price": override.price_override if override and override.price_override is not None else item.price,
        "effective_available": (
            override.is_available
            if override and override.is_available is not None
            else item.is_available
        ),
    })


@router.get("/context", response_model=MenuContextOut)
def get_menu_context(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.view")),
):
    permissions = get_user_permission_codes(current_user, db)
    can_manage_menu = "menu.manage" in permissions
    branch_scoped = bool(current_user.user_branches)
    return MenuContextOut(
        can_manage_menu=can_manage_menu,
        can_manage_catalog=can_manage_menu and not branch_scoped,
        branch_scoped=branch_scoped,
    )


@router.get("/branches", response_model=list[BranchOut])
def list_menu_branches(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.view")),
):
    query = select(Branch).where(
        Branch.restaurant_id == current_user.restaurant_id,
        Branch.is_active.is_(True),
    )
    allowed_branch_ids = {assignment.branch_id for assignment in current_user.user_branches}
    if allowed_branch_ids:
        query = query.where(Branch.id.in_(allowed_branch_ids))
    return db.scalars(query.order_by(Branch.name)).all()


@router.get("/categories", response_model=list[MenuCategoryOut])
def list_categories(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.view")),
):
    return db.scalars(
        select(MenuCategory)
        .where(MenuCategory.restaurant_id == current_user.restaurant_id)
        .order_by(MenuCategory.sort_order, MenuCategory.name_en)
    ).all()


@router.post(
    "/categories",
    response_model=MenuCategoryOut,
    status_code=status.HTTP_201_CREATED,
)
def create_category(
    payload: MenuCategoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    require_restaurant_menu_scope(current_user)
    category = MenuCategory(restaurant_id=current_user.restaurant_id, **payload.model_dump())
    db.add(category)
    db.flush()
    audit(db, current_user, "menu.category.created", "menu_category", category.id, payload.model_dump(mode="json"))
    db.commit()
    db.refresh(category)
    return category


@router.patch("/categories/{category_id}", response_model=MenuCategoryOut)
def update_category(
    category_id: uuid.UUID,
    payload: MenuCategoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    require_restaurant_menu_scope(current_user)
    category = get_category(db, category_id, current_user)
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(category, key, value)
    db.flush()
    audit(db, current_user, "menu.category.updated", "menu_category", category.id, payload.model_dump(mode="json", exclude_unset=True))
    db.commit()
    db.refresh(category)
    return category


@router.delete("/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(
    category_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    require_restaurant_menu_scope(current_user)
    category = get_category(db, category_id, current_user)
    if db.scalar(select(MenuItem.id).where(MenuItem.category_id == category.id).limit(1)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Move or delete this category's menu items before deleting it",
        )
    audit(db, current_user, "menu.category.deleted", "menu_category", category.id, {
        "name_en": category.name_en,
        "name_lo": category.name_lo,
    })
    db.delete(category)
    db.commit()


@router.get("/items", response_model=list[MenuItemOut])
def list_items(
    category_id: uuid.UUID | None = None,
    branch_id: uuid.UUID | None = None,
    search: str | None = Query(default=None, min_length=1, max_length=100),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.view")),
):
    if branch_id is not None:
        get_branch(db, branch_id, current_user)
    query = select(MenuItem).where(MenuItem.restaurant_id == current_user.restaurant_id)
    if category_id is not None:
        query = query.where(MenuItem.category_id == category_id)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(
            MenuItem.name_lo.ilike(pattern)
            | MenuItem.name_en.ilike(pattern)
            | MenuItem.description_lo.ilike(pattern)
            | MenuItem.description_en.ilike(pattern)
        )
    items = db.scalars(
        query.order_by(MenuItem.name_en).limit(limit).offset(offset)
    ).unique().all()
    allowed_branch_ids = {assignment.branch_id for assignment in current_user.user_branches}
    return [
        serialize_item(item, branch_id, allowed_branch_ids if allowed_branch_ids else None)
        for item in items
    ]


@router.get("/items/{item_id}", response_model=MenuItemOut)
def get_menu_item(
    item_id: uuid.UUID,
    branch_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.view")),
):
    if branch_id is not None:
        get_branch(db, branch_id, current_user)
    allowed_branch_ids = {assignment.branch_id for assignment in current_user.user_branches}
    return serialize_item(
        get_item(db, item_id, current_user),
        branch_id,
        allowed_branch_ids if allowed_branch_ids else None,
    )


@router.post("/items", response_model=MenuItemOut, status_code=status.HTTP_201_CREATED)
def create_menu_item(
    payload: MenuItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    require_restaurant_menu_scope(current_user)
    category = get_category(db, payload.category_id, current_user)
    if not category.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Menu category is inactive")
    values = payload.model_dump(exclude={"modifier_group_ids"})
    item = MenuItem(restaurant_id=current_user.restaurant_id, **values)
    db.add(item)
    sync_modifier_groups(db, item, payload.modifier_group_ids, current_user)
    db.flush()
    audit(db, current_user, "menu.item.created", "menu_item", item.id, payload.model_dump(mode="json"))
    db.commit()
    db.refresh(item)
    allowed_branch_ids = {assignment.branch_id for assignment in current_user.user_branches}
    return serialize_item(item, visible_branch_ids=allowed_branch_ids if allowed_branch_ids else None)


@router.patch("/items/{item_id}", response_model=MenuItemOut)
def update_menu_item(
    item_id: uuid.UUID,
    payload: MenuItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    require_restaurant_menu_scope(current_user)
    item = get_item(db, item_id, current_user)
    changes = payload.model_dump(exclude_unset=True, exclude={"modifier_group_ids"})
    if "category_id" in changes:
        category = get_category(db, changes["category_id"], current_user)
        if not category.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Menu category is inactive")
    for key, value in changes.items():
        setattr(item, key, value)
    if payload.modifier_group_ids is not None:
        sync_modifier_groups(db, item, payload.modifier_group_ids, current_user)
    db.flush()
    audit(db, current_user, "menu.item.updated", "menu_item", item.id, payload.model_dump(mode="json", exclude_unset=True))
    db.commit()
    db.refresh(item)
    allowed_branch_ids = {assignment.branch_id for assignment in current_user.user_branches}
    return serialize_item(item, visible_branch_ids=allowed_branch_ids if allowed_branch_ids else None)


@router.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_menu_item(
    item_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    require_restaurant_menu_scope(current_user)
    item = get_item(db, item_id, current_user)
    if db.scalar(select(OrderItem.id).where(OrderItem.menu_item_id == item.id).limit(1)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Menu items referenced by historical orders cannot be deleted; mark the item unavailable instead",
        )
    old_image = item.image_url
    audit(db, current_user, "menu.item.deleted", "menu_item", item.id, {
        "name_en": item.name_en,
        "name_lo": item.name_lo,
    })
    db.delete(item)
    db.commit()
    remove_managed_image(old_image)


@router.put(
    "/items/{item_id}/branches/{branch_id}",
    response_model=MenuItemBranchOutWithEffective,
)
def update_branch_menu_item(
    item_id: uuid.UUID,
    branch_id: uuid.UUID,
    payload: MenuItemBranchUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    item = get_item(db, item_id, current_user)
    branch = get_branch(db, branch_id, current_user, require_active=True)
    override = db.get(MenuItemBranch, (item.id, branch.id))
    updates = payload.model_dump(exclude_unset=True)
    if override is None:
        if all(value is None for value in updates.values()):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No branch override values supplied")
        override = MenuItemBranch(menu_item_id=item.id, branch_id=branch.id)
        db.add(override)
    for key, value in updates.items():
        setattr(override, key, value)
    if override.price_override is None and override.is_available is None:
        db.delete(override)
        db.flush()
        audit(db, current_user, "menu.branch_override.cleared", "menu_item", item.id, {
            "branch_id": str(branch.id),
        })
        db.commit()
        return MenuItemBranchOutWithEffective(
            menu_item_id=item.id,
            branch_id=branch.id,
            price_override=None,
            is_available=None,
            effective_price=item.price,
            effective_available=item.is_available,
        )
    db.flush()
    audit(db, current_user, "menu.branch_override.updated", "menu_item", item.id, {
        "branch_id": str(branch.id),
        **payload.model_dump(mode="json", exclude_unset=True),
    })
    db.commit()
    return MenuItemBranchOutWithEffective(
        menu_item_id=item.id,
        branch_id=branch.id,
        price_override=override.price_override,
        is_available=override.is_available,
        effective_price=override.price_override if override.price_override is not None else item.price,
        effective_available=(
            override.is_available if override.is_available is not None else item.is_available
        ),
    )


@router.delete(
    "/items/{item_id}/branches/{branch_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_branch_menu_item_override(
    item_id: uuid.UUID,
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    item = get_item(db, item_id, current_user)
    branch = get_branch(db, branch_id, current_user)
    override = db.get(MenuItemBranch, (item.id, branch.id))
    if override is not None:
        audit(db, current_user, "menu.branch_override.deleted", "menu_item", item.id, {
            "branch_id": str(branch.id),
        })
        db.delete(override)
        db.commit()


@router.get("/modifier-groups", response_model=list[MenuModifierGroupOut])
def list_modifier_groups(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.view")),
):
    return db.scalars(
        select(MenuModifierGroup)
        .where(MenuModifierGroup.restaurant_id == current_user.restaurant_id)
        .order_by(MenuModifierGroup.name_en)
    ).unique().all()


@router.get("/modifier-groups/{group_id}", response_model=MenuModifierGroupOut)
def get_menu_modifier_group(
    group_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.view")),
):
    return get_modifier_group(db, group_id, current_user)


@router.post(
    "/modifier-groups",
    response_model=MenuModifierGroupOut,
    status_code=status.HTTP_201_CREATED,
)
def create_menu_modifier_group(
    payload: MenuModifierGroupCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    require_restaurant_menu_scope(current_user)
    group = MenuModifierGroup(restaurant_id=current_user.restaurant_id, **payload.model_dump())
    db.add(group)
    db.flush()
    audit(db, current_user, "menu.modifier_group.created", "menu_modifier_group", group.id, payload.model_dump())
    db.commit()
    db.refresh(group)
    return group


@router.patch("/modifier-groups/{group_id}", response_model=MenuModifierGroupOut)
def update_menu_modifier_group(
    group_id: uuid.UUID,
    payload: MenuModifierGroupUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    require_restaurant_menu_scope(current_user)
    group = get_modifier_group(db, group_id, current_user)
    changes = payload.model_dump(exclude_unset=True)
    minimum = changes.get("min_selection", group.min_selection)
    maximum = changes.get("max_selection", group.max_selection)
    if minimum > maximum:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="min_selection cannot exceed max_selection")
    for key, value in changes.items():
        setattr(group, key, value)
    db.flush()
    audit(db, current_user, "menu.modifier_group.updated", "menu_modifier_group", group.id, payload.model_dump(mode="json", exclude_unset=True))
    db.commit()
    db.refresh(group)
    return group


@router.delete("/modifier-groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_menu_modifier_group(
    group_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    require_restaurant_menu_scope(current_user)
    group = get_modifier_group(db, group_id, current_user)
    audit(db, current_user, "menu.modifier_group.deleted", "menu_modifier_group", group.id, {
        "name_en": group.name_en,
        "name_lo": group.name_lo,
    })
    db.delete(group)
    db.commit()


@router.post(
    "/modifier-groups/{group_id}/options",
    response_model=MenuModifierOptionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_menu_modifier_option(
    group_id: uuid.UUID,
    payload: MenuModifierOptionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    require_restaurant_menu_scope(current_user)
    group = get_modifier_group(db, group_id, current_user)
    option = MenuModifierOption(group_id=group.id, **payload.model_dump())
    db.add(option)
    db.flush()
    audit(db, current_user, "menu.modifier_option.created", "menu_modifier_option", option.id, payload.model_dump(mode="json"))
    db.commit()
    db.refresh(option)
    return option


@router.patch(
    "/modifier-groups/{group_id}/options/{option_id}",
    response_model=MenuModifierOptionOut,
)
def update_menu_modifier_option(
    group_id: uuid.UUID,
    option_id: uuid.UUID,
    payload: MenuModifierOptionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    require_restaurant_menu_scope(current_user)
    group = get_modifier_group(db, group_id, current_user)
    option = db.scalar(
        select(MenuModifierOption).where(
            MenuModifierOption.id == option_id,
            MenuModifierOption.group_id == group.id,
        )
    )
    if option is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Modifier option not found")
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(option, key, value)
    db.flush()
    audit(db, current_user, "menu.modifier_option.updated", "menu_modifier_option", option.id, payload.model_dump(mode="json", exclude_unset=True))
    db.commit()
    db.refresh(option)
    return option


@router.delete(
    "/modifier-groups/{group_id}/options/{option_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_menu_modifier_option(
    group_id: uuid.UUID,
    option_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    require_restaurant_menu_scope(current_user)
    group = get_modifier_group(db, group_id, current_user)
    option = db.scalar(
        select(MenuModifierOption).where(
            MenuModifierOption.id == option_id,
            MenuModifierOption.group_id == group.id,
        )
    )
    if option is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Modifier option not found")
    audit(db, current_user, "menu.modifier_option.deleted", "menu_modifier_option", option.id, {
        "name_en": option.name_en,
        "name_lo": option.name_lo,
    })
    db.delete(option)
    db.commit()


@router.post("/items/{item_id}/image", response_model=MenuItemOut)
def upload_menu_item_image(
    item_id: uuid.UUID,
    image: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("menu.manage")),
):
    require_restaurant_menu_scope(current_user)
    item = get_item(db, item_id, current_user)
    contents = image.file.read(MAX_IMAGE_BYTES + 1)
    if len(contents) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Image must be 5 MB or smaller")
    media_types = {
        "JPEG": ("image/jpeg", ".jpg"),
        "PNG": ("image/png", ".png"),
        "WEBP": ("image/webp", ".webp"),
    }
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(contents)) as source:
                image_format = source.format
                if source.width * source.height > MAX_IMAGE_PIXELS:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail="Image dimensions exceed the 20 megapixel limit",
                    )
                source.verify()
            if image_format not in media_types:
                raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Use a JPEG, PNG, or WebP image")
            expected_type, extension = media_types[image_format]
            if image.content_type != expected_type:
                raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Image content type does not match the file")
            with Image.open(io.BytesIO(contents)) as source:
                normalized = ImageOps.exif_transpose(source)
                normalized.thumbnail((4096, 4096))
                if image_format == "JPEG":
                    normalized = normalized.convert("RGB")
                elif image_format == "PNG" and normalized.mode not in ("RGB", "RGBA", "L", "LA"):
                    normalized = normalized.convert("RGBA")
                elif image_format == "WEBP" and normalized.mode not in ("RGB", "RGBA"):
                    normalized = normalized.convert("RGBA")
                output = io.BytesIO()
                normalized.save(output, format=image_format, optimize=True)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The uploaded file is not a valid supported image") from exc

    encoded = output.getvalue()
    if len(encoded) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Processed image exceeds the 5 MB limit")
    filename = f"{uuid.uuid4()}{extension}"
    destination = MENU_IMAGE_DIR / filename
    destination.write_bytes(encoded)
    old_image = item.image_url
    item.image_url = f"/uploads/menu/{filename}"
    try:
        db.flush()
        audit(db, current_user, "menu.item.image_updated", "menu_item", item.id, {
            "image_url": item.image_url,
        })
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        destination.unlink(missing_ok=True)
        raise
    db.refresh(item)
    remove_managed_image(old_image)
    allowed_branch_ids = {assignment.branch_id for assignment in current_user.user_branches}
    return serialize_item(item, visible_branch_ids=allowed_branch_ids if allowed_branch_ids else None)


def remove_managed_image(image_url: str | None) -> None:
    if not image_url or not image_url.startswith("/uploads/menu/"):
        return
    filename = Path(image_url).name
    if filename:
        (MENU_IMAGE_DIR / filename).unlink(missing_ok=True)
