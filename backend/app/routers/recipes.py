import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.dependencies import require_permission
from app.models import AuditLog, Branch, Ingredient, MenuItem, Recipe, RecipeItem, User
from app.routers.inventory import InventoryItem


class IngredientCreate(BaseModel):
    branch_id: uuid.UUID
    inventory_item_id: uuid.UUID | None = None
    sku: str = Field(min_length=1, max_length=50)
    name_lo: str = Field(min_length=1, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    unit: str = Field(min_length=1, max_length=30)
    current_stock: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=3)
    reorder_level: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=3)
    cost_per_unit: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2)


class RecipeItemCreate(BaseModel):
    ingredient_id: uuid.UUID
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=3)
    unit_cost: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2)
    waste_percentage: Decimal = Field(default=Decimal("0"), ge=0, le=100, max_digits=5, decimal_places=2)


class RecipeCreate(BaseModel):
    branch_id: uuid.UUID
    menu_item_id: uuid.UUID
    name_lo: str | None = Field(default=None, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    yield_quantity: Decimal = Field(default=Decimal("1"), gt=0, max_digits=12, decimal_places=3)
    items: list[RecipeItemCreate] = Field(default_factory=list)


router = APIRouter(prefix="/api/recipes", tags=["Recipes"])


def _ensure_branch(db: Session, user: User, branch_id: uuid.UUID) -> Branch:
    query = select(Branch).where(
        Branch.id == branch_id,
        Branch.restaurant_id == user.restaurant_id,
        Branch.is_active.is_(True),
    )
    allowed = {item.branch_id for item in user.user_branches}
    if allowed:
        query = query.where(Branch.id.in_(allowed))
    branch = db.scalar(query)
    if branch is None:
        raise HTTPException(status_code=404, detail="Branch not found")
    return branch


def _audit(db: Session, user: User, action: str, entity_id: uuid.UUID, details: dict) -> None:
    db.add(
        AuditLog(
            restaurant_id=user.restaurant_id,
            actor_id=user.id,
            action=action,
            entity_type="recipe",
            entity_id=entity_id,
            details=details,
        )
    )


@router.post("/ingredients")
def create_ingredient(
    payload: IngredientCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("inventory.manage")),
):
    branch = _ensure_branch(db, current_user, payload.branch_id)
    inventory_item = None
    if payload.inventory_item_id is not None:
        inventory_item = db.scalar(
            select(InventoryItem).where(
                InventoryItem.id == payload.inventory_item_id,
                InventoryItem.branch_id == branch.id,
                InventoryItem.restaurant_id == current_user.restaurant_id,
            ).with_for_update()
        )
        if inventory_item is None:
            raise HTTPException(status_code=404, detail="Linked inventory item not found")
        existing_link = db.scalar(
            select(Ingredient).where(
                Ingredient.inventory_item_id == inventory_item.id,
                Ingredient.branch_id == branch.id,
            )
        )
        if existing_link is not None:
            raise HTTPException(status_code=409, detail="Inventory item already linked to an ingredient")

    sku = payload.sku.strip().upper()
    duplicate = db.scalar(
        select(Ingredient).where(Ingredient.branch_id == branch.id, Ingredient.sku == sku)
    )
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="Ingredient SKU already exists")

    ingredient = Ingredient(
        restaurant_id=current_user.restaurant_id,
        branch_id=branch.id,
        inventory_item_id=inventory_item.id if inventory_item else None,
        sku=sku,
        name_lo=payload.name_lo.strip(),
        name_en=payload.name_en.strip() if payload.name_en else None,
        unit=payload.unit.strip(),
        current_stock=inventory_item.current_stock if inventory_item else payload.current_stock,
        reorder_level=payload.reorder_level,
        cost_per_unit=inventory_item.unit_cost if inventory_item else payload.cost_per_unit,
    )
    db.add(ingredient)
    db.flush()
    _audit(
        db,
        current_user,
        "recipe.ingredient.created",
        ingredient.id,
        {"branch_id": str(branch.id), "sku": sku},
    )
    db.commit()
    db.refresh(ingredient)
    return ingredient


@router.get("/ingredients")
def list_ingredients(
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("inventory.view")),
):
    _ensure_branch(db, current_user, branch_id)
    return db.scalars(
        select(Ingredient)
        .where(
            Ingredient.restaurant_id == current_user.restaurant_id,
            Ingredient.branch_id == branch_id,
            Ingredient.is_active.is_(True),
        )
        .order_by(Ingredient.name_lo)
    ).all()


@router.post("")
def upsert_recipe(
    payload: RecipeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("inventory.manage")),
):
    branch = _ensure_branch(db, current_user, payload.branch_id)
    menu_item = db.scalar(
        select(MenuItem).where(
            MenuItem.id == payload.menu_item_id,
            MenuItem.restaurant_id == current_user.restaurant_id,
        )
    )
    if menu_item is None:
        raise HTTPException(status_code=404, detail="Menu item not found")

    recipe = db.scalar(
        select(Recipe)
        .where(
            Recipe.branch_id == branch.id,
            Recipe.menu_item_id == menu_item.id,
        )
        .execution_options(populate_existing=True)
        .options(selectinload(Recipe.items))
        .with_for_update()
    )
    if recipe is None:
        recipe = Recipe(
            restaurant_id=current_user.restaurant_id,
            branch_id=branch.id,
            menu_item_id=menu_item.id,
            name_lo=payload.name_lo,
            name_en=payload.name_en,
            yield_quantity=payload.yield_quantity,
            is_active=True,
        )
        db.add(recipe)
        db.flush()
    else:
        recipe.name_lo = payload.name_lo
        recipe.name_en = payload.name_en
        recipe.yield_quantity = payload.yield_quantity
        recipe.is_active = True
        db.query(RecipeItem).filter(RecipeItem.recipe_id == recipe.id).delete()
        db.flush()

    seen: set[uuid.UUID] = set()
    for line in payload.items:
        if line.ingredient_id in seen:
            raise HTTPException(status_code=409, detail="Duplicate ingredient in recipe")
        ingredient = db.scalar(
            select(Ingredient).where(
                Ingredient.id == line.ingredient_id,
                Ingredient.branch_id == branch.id,
                Ingredient.restaurant_id == current_user.restaurant_id,
                Ingredient.is_active.is_(True),
            )
        )
        if ingredient is None:
            raise HTTPException(status_code=404, detail="Ingredient not found")
        seen.add(line.ingredient_id)
        db.add(
            RecipeItem(
                recipe_id=recipe.id,
                ingredient_id=ingredient.id,
                quantity=line.quantity,
                unit_cost=line.unit_cost,
                waste_percentage=line.waste_percentage,
            )
        )

    _audit(
        db,
        current_user,
        "recipe.updated",
        recipe.id,
        {"branch_id": str(branch.id), "menu_item_id": str(menu_item.id), "item_count": len(payload.items)},
    )
    db.commit()
    db.refresh(recipe)
    return recipe
