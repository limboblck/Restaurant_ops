"""Idempotent recipe stock reservation and consumption for restaurant orders."""
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    IdempotencyRecord,
    Ingredient,
    OrderItem,
    Recipe,
    RecipeItem,
    RestaurantOrder,
    User,
)
from app.routers.inventory import InventoryItem, InventoryMovement, StockReservation


CENT = Decimal("0.01")
ZERO = Decimal("0")
HUNDRED = Decimal("100")


def _decimal(value: Decimal | str | int) -> Decimal:
    return Decimal(str(value))


def _quantity_for(order_item: OrderItem, recipe: Recipe, recipe_item: RecipeItem) -> Decimal:
    yield_quantity = _decimal(recipe.yield_quantity)
    if yield_quantity <= ZERO:
        yield_quantity = Decimal("1")
    waste_multiplier = Decimal("1") + _decimal(recipe_item.waste_percentage) / HUNDRED
    return (
        _decimal(recipe_item.quantity)
        * Decimal(order_item.quantity)
        * waste_multiplier
        / yield_quantity
    ).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def _reserved_elsewhere(
    db: Session,
    column,
    resource_id: uuid.UUID,
    order_id: uuid.UUID,
    branch_id: uuid.UUID,
) -> Decimal:
    query = select(func.coalesce(func.sum(StockReservation.quantity), 0)).where(
        column == resource_id,
        StockReservation.branch_id == branch_id,
        StockReservation.status == "reserved",
        StockReservation.order_id != order_id,
    )
    return _decimal(db.scalar(query) or ZERO)


def sync_order_stock_reservations(
    db: Session,
    order: RestaurantOrder,
    user: User,
) -> None:
    """Reserve recipe stock for the current active order lines without consuming it."""
    lines = db.scalars(
        select(OrderItem)
        .where(OrderItem.order_id == order.id, OrderItem.is_active.is_(True))
        .order_by(OrderItem.id)
    ).all()
    desired: dict[tuple[uuid.UUID, uuid.UUID], tuple[Decimal, uuid.UUID | None]] = {}
    ingredients: dict[uuid.UUID, Ingredient] = {}
    inventory_ids: set[uuid.UUID] = set()

    for line in lines:
        recipe = db.scalar(
            select(Recipe)
            .where(
                Recipe.branch_id == order.branch_id,
                Recipe.restaurant_id == user.restaurant_id,
                Recipe.menu_item_id == line.menu_item_id,
                Recipe.is_active.is_(True),
            ).with_for_update()
        )
        if recipe is None:
            continue
        recipe_items = db.scalars(
            select(RecipeItem)
            .where(RecipeItem.recipe_id == recipe.id)
            .order_by(RecipeItem.ingredient_id)
            .with_for_update()
        ).all()
        for recipe_item in recipe_items:
            ingredient = db.scalar(
                select(Ingredient).where(
                    Ingredient.id == recipe_item.ingredient_id,
                    Ingredient.branch_id == order.branch_id,
                    Ingredient.restaurant_id == user.restaurant_id,
                    Ingredient.is_active.is_(True),
                )
            )
            if ingredient is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Recipe ingredient is missing or inactive",
                )
            key = (line.id, ingredient.id)
            quantity, _ = desired.get(key, (ZERO, ingredient.inventory_item_id))
            desired[key] = (
                quantity + _quantity_for(line, recipe, recipe_item),
                ingredient.inventory_item_id,
            )
            ingredients[ingredient.id] = ingredient
            if ingredient.inventory_item_id is not None:
                inventory_ids.add(ingredient.inventory_item_id)

    existing_rows = db.scalars(
        select(StockReservation)
        .where(StockReservation.order_id == order.id)
        .with_for_update()
    ).all()

    locked_ingredients = {
        row.id: row
        for row in db.scalars(
            select(Ingredient)
            .where(Ingredient.id.in_(sorted(ingredients, key=str)))
            .order_by(Ingredient.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
    } if ingredients else {}
    locked_inventory = {
        row.id: row
        for row in db.scalars(
            select(InventoryItem)
            .where(InventoryItem.id.in_(sorted(inventory_ids, key=str)))
            .order_by(InventoryItem.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
    } if inventory_ids else {}

    ingredient_totals: dict[uuid.UUID, Decimal] = {}
    inventory_totals: dict[uuid.UUID, Decimal] = {}
    for (_, ingredient_id), (quantity, inventory_id) in desired.items():
        ingredient_totals[ingredient_id] = ingredient_totals.get(ingredient_id, ZERO) + quantity
        if inventory_id is not None:
            inventory_totals[inventory_id] = inventory_totals.get(inventory_id, ZERO) + quantity

    for ingredient_id, quantity in ingredient_totals.items():
        ingredient = locked_ingredients.get(ingredient_id)
        if ingredient is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Recipe ingredient is missing")
        unavailable = _reserved_elsewhere(
            db, StockReservation.ingredient_id, ingredient_id, order.id, order.branch_id
        )
        if _decimal(ingredient.current_stock) - unavailable < quantity:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Insufficient available stock for ingredient {ingredient.name_lo}",
            )

    for inventory_id, quantity in inventory_totals.items():
        inventory_item = locked_inventory.get(inventory_id)
        if inventory_item is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Linked inventory item is missing")
        unavailable = _reserved_elsewhere(
            db, StockReservation.inventory_item_id, inventory_id, order.id, order.branch_id
        )
        if _decimal(inventory_item.current_stock) - unavailable < quantity:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Insufficient available inventory stock for {inventory_item.name_lo}",
            )

    existing_by_key = {(row.order_item_id, row.ingredient_id): row for row in existing_rows}
    changed = False
    released_count = 0
    for key, (quantity, inventory_id) in desired.items():
        row = existing_by_key.pop(key, None)
        if row is None:
            row = StockReservation(
                restaurant_id=user.restaurant_id,
                branch_id=order.branch_id,
                order_id=order.id,
                order_item_id=key[0],
                ingredient_id=key[1],
                inventory_item_id=inventory_id,
                quantity=quantity,
                status="reserved",
            )
            db.add(row)
            changed = True
        else:
            if (
                row.status != "reserved"
                or row.quantity != quantity
                or row.inventory_item_id != inventory_id
            ):
                changed = True
            row.quantity = quantity
            row.inventory_item_id = inventory_id
            row.status = "reserved"
            row.resolved_at = None

    for row in existing_by_key.values():
        if row.status == "reserved":
            row.status = "released"
            row.resolved_at = datetime.now(timezone.utc)
            changed = True
            released_count += 1

    if changed:
        db.add(
            AuditLog(
                restaurant_id=user.restaurant_id,
                actor_id=user.id,
                action="inventory.stock_reserved",
                entity_type="order",
                entity_id=order.id,
                details={
                    "active_reservation_count": len(desired),
                    "released_reservation_count": released_count,
                },
            )
        )


def release_order_stock_reservations(
    db: Session,
    order: RestaurantOrder,
    user: User,
) -> None:
    rows = db.scalars(
        select(StockReservation)
        .where(StockReservation.order_id == order.id, StockReservation.status == "reserved")
        .with_for_update()
    ).all()
    if not rows:
        return
    now = datetime.now(timezone.utc)
    for row in rows:
        row.status = "released"
        row.resolved_at = now
    db.add(
        AuditLog(
            restaurant_id=user.restaurant_id,
            actor_id=user.id,
            action="inventory.stock_reservations_released",
            entity_type="order",
            entity_id=order.id,
            details={"reservation_count": len(rows)},
        )
    )


def deduct_completed_order_stock(
    db: Session,
    order: RestaurantOrder,
    user: User,
) -> dict:
    """Deduct recipe ingredients once for a completed order."""
    operation_key = f"order-fulfilled:{order.id}"
    existing = db.scalar(
        select(IdempotencyRecord)
        .where(
            IdempotencyRecord.scope == "stock-deduction",
            IdempotencyRecord.operation_key == operation_key,
        )
        .with_for_update()
    )
    if existing is not None:
        snapshot = existing.response_snapshot or {}
        return snapshot

    deductions: list[dict] = []
    active_items = [item for item in order.items if item.is_active]

    for order_item in active_items:
        recipe = db.scalar(
            select(Recipe)
            .where(
                Recipe.branch_id == order.branch_id,
                Recipe.restaurant_id == user.restaurant_id,
                Recipe.menu_item_id == order_item.menu_item_id,
                Recipe.is_active.is_(True),
            )
            .with_for_update()
        )
        if recipe is None:
            continue

        recipe_items = db.scalars(
            select(RecipeItem)
            .where(RecipeItem.recipe_id == recipe.id)
            .order_by(RecipeItem.ingredient_id)
            .with_for_update()
        ).all()

        for recipe_item in recipe_items:
            ingredient = db.scalar(
                select(Ingredient)
                .where(
                    Ingredient.id == recipe_item.ingredient_id,
                    Ingredient.branch_id == order.branch_id,
                    Ingredient.restaurant_id == user.restaurant_id,
                    Ingredient.is_active.is_(True),
                )
                .with_for_update()
            )
            if ingredient is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Recipe ingredient is missing or inactive",
                )

            required = _quantity_for(order_item, recipe, recipe_item)

            before = _decimal(ingredient.current_stock)
            after = before - required
            reserved_for_others = _reserved_elsewhere(
                db, StockReservation.ingredient_id, ingredient.id, order.id, order.branch_id
            )
            if after < reserved_for_others:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Insufficient unreserved stock for ingredient {ingredient.name_lo}",
                )
            ingredient.current_stock = after.quantize(
                Decimal("0.001"),
                rounding=ROUND_HALF_UP,
            )

            linked_item_id = ingredient.inventory_item_id
            if linked_item_id is not None:
                inventory_item = db.scalar(
                    select(InventoryItem)
                    .where(
                        InventoryItem.id == linked_item_id,
                        InventoryItem.branch_id == order.branch_id,
                        InventoryItem.restaurant_id == user.restaurant_id,
                    )
                    .with_for_update()
                )
                if inventory_item is None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Linked inventory item missing for {ingredient.name_lo}",
                    )

                inventory_before = _decimal(inventory_item.current_stock)
                inventory_after = inventory_before - required
                reserved_for_others = _reserved_elsewhere(
                    db,
                    StockReservation.inventory_item_id,
                    inventory_item.id,
                    order.id,
                    order.branch_id,
                )
                if inventory_after < reserved_for_others:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Insufficient unreserved inventory stock for {ingredient.name_lo}",
                    )

                inventory_item.current_stock = inventory_after
                movement_key = f"{operation_key}:{inventory_item.id}"
                existing_movement = db.scalar(
                    select(InventoryMovement).where(
                        InventoryMovement.branch_id == order.branch_id,
                        InventoryMovement.dedupe_key == movement_key,
                    )
                )
                if existing_movement is None:
                    db.add(
                        InventoryMovement(
                            item_id=inventory_item.id,
                            branch_id=order.branch_id,
                            movement_type="stock_out",
                            quantity_delta=-required,
                            balance_before=inventory_before,
                            balance_after=inventory_after,
                            unit_cost=inventory_item.unit_cost,
                            reason=f"Recipe consumption for completed order {order.order_number}",
                            dedupe_key=movement_key,
                            created_by=user.id,
                        )
                    )

            deductions.append(
                {
                    "ingredient_id": str(ingredient.id),
                    "quantity": str(required),
                    "menu_item_id": str(order_item.menu_item_id),
                    "unit_cost": str(_decimal(ingredient.cost_per_unit)),
                    "total_cost": str(
                        (_decimal(ingredient.cost_per_unit) * required).quantize(
                            Decimal("0.01"),
                            rounding=ROUND_HALF_UP,
                        )
                    ),
                }
            )

    reservations = db.scalars(
        select(StockReservation)
        .where(StockReservation.order_id == order.id, StockReservation.status == "reserved")
        .with_for_update()
    ).all()
    now = datetime.now(timezone.utc)
    for reservation in reservations:
        reservation.status = "consumed"
        reservation.resolved_at = now

    snapshot = {
        "order_id": str(order.id),
        "deductions": deductions,
        "reservation_count": len(reservations),
    }
    db.add(
        IdempotencyRecord(
            scope="stock-deduction",
            operation_key=operation_key,
            request_hash=uuid.uuid5(
                uuid.NAMESPACE_URL,
                operation_key,
            ).hex,
            result_entity_type="order",
            result_entity_id=order.id,
            response_snapshot=snapshot,
        )
    )
    db.add(
        AuditLog(
            restaurant_id=user.restaurant_id,
            actor_id=user.id,
            action="inventory.order_consumed",
            entity_type="order",
            entity_id=order.id,
            details=snapshot,
        )
    )
    return snapshot
