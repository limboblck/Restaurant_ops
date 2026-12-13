import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.database import SessionLocal
from app.models import AuditLog, IdempotencyRecord, Ingredient
from app.routers.inventory import InventoryItem, InventoryMovement, StockReservation
from test_orders import client, create_branch, create_order, create_pos_context, login_headers


def create_inventory_item(headers, branch_id, sku, stock="0", barcode=None):
    response = client.post(
        "/api/inventory",
        headers=headers,
        json={
            "branch_id": branch_id,
            "sku": sku,
            "barcode": barcode,
            "name_lo": f"ວັດຖຸດິບ {sku}",
            "name_en": f"Ingredient {sku}",
            "category": "food",
            "unit": "kg",
            "current_stock": stock,
            "reorder_level": "1",
            "unit_cost": "12000",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_stock_transfer_deducts_on_dispatch_and_adds_on_receipt_once():
    headers = login_headers()
    context = create_pos_context(headers)
    target_branch = create_branch(headers, context["restaurant_id"], "Transfer")
    sku = f"TR-{uuid.uuid4().hex[:8]}"
    source = create_inventory_item(headers, context["branch"]["id"], sku, "5")
    destination = create_inventory_item(headers, target_branch["id"], sku, "1")
    source_ingredient = client.post(
        "/api/recipes/ingredients",
        headers=headers,
        json={
            "branch_id": context["branch"]["id"],
            "inventory_item_id": source["id"],
            "sku": f"SI-{uuid.uuid4().hex[:8]}",
            "name_lo": "ວັດຖຸຕົ້ນທາງ",
            "unit": "kg",
            "current_stock": "0",
            "reorder_level": "0",
            "cost_per_unit": "0",
        },
    )
    destination_ingredient = client.post(
        "/api/recipes/ingredients",
        headers=headers,
        json={
            "branch_id": target_branch["id"],
            "inventory_item_id": destination["id"],
            "sku": f"DI-{uuid.uuid4().hex[:8]}",
            "name_lo": "ວັດຖຸປາຍທາງ",
            "unit": "kg",
            "current_stock": "0",
            "reorder_level": "0",
            "cost_per_unit": "0",
        },
    )
    assert source_ingredient.status_code == 200, source_ingredient.text
    assert destination_ingredient.status_code == 200, destination_ingredient.text

    created = client.post(
        "/api/inventory/transfers",
        headers=headers,
        json={
            "source_branch_id": context["branch"]["id"],
            "destination_branch_id": target_branch["id"],
            "items": [{"source_inventory_item_id": source["id"], "quantity": "2.125"}],
        },
    )
    assert created.status_code == 201, created.text
    transfer_id = created.json()["id"]
    assert created.json()["status"] == "draft"

    dispatched = client.post(f"/api/inventory/transfers/{transfer_id}/dispatch", headers=headers)
    assert dispatched.status_code == 200, dispatched.text
    assert dispatched.json()["status"] == "in_transit"
    again_dispatched = client.post(f"/api/inventory/transfers/{transfer_id}/dispatch", headers=headers)
    assert again_dispatched.status_code == 200, again_dispatched.text

    received = client.post(f"/api/inventory/transfers/{transfer_id}/receive", headers=headers)
    assert received.status_code == 200, received.text
    assert received.json()["status"] == "received"
    again_received = client.post(f"/api/inventory/transfers/{transfer_id}/receive", headers=headers)
    assert again_received.status_code == 200, again_received.text

    with SessionLocal() as db:
        source_row = db.get(InventoryItem, uuid.UUID(source["id"]))
        destination_row = db.get(InventoryItem, uuid.UUID(destination["id"]))
        source_ingredient_row = db.get(Ingredient, uuid.UUID(source_ingredient.json()["id"]))
        destination_ingredient_row = db.get(Ingredient, uuid.UUID(destination_ingredient.json()["id"]))
        assert source_row is not None and source_row.current_stock == Decimal("2.875")
        assert destination_row is not None and destination_row.current_stock == Decimal("3.125")
        assert source_ingredient_row is not None and source_ingredient_row.current_stock == Decimal("2.875")
        assert destination_ingredient_row is not None and destination_ingredient_row.current_stock == Decimal("3.125")
        movements = db.scalars(
            select(InventoryMovement).where(
                InventoryMovement.dedupe_key.like(f"transfer:{transfer_id}:%")
            )
        ).all()
        assert len(movements) == 2
        transfer_audits = db.scalars(
            select(AuditLog).where(
                AuditLog.entity_type == "stock_transfer",
                AuditLog.entity_id == uuid.UUID(transfer_id),
            )
        ).all()
        assert {entry.action for entry in transfer_audits} >= {
            "inventory.transfer_created",
            "inventory.transfer_dispatched",
            "inventory.transfer_received",
        }


def test_order_reservations_block_overbooking_release_on_cancel_and_consume_on_completion():
    headers = login_headers()
    context = create_pos_context(headers)
    branch_id = context["branch"]["id"]
    inventory = create_inventory_item(headers, branch_id, f"RS-{uuid.uuid4().hex[:8]}", "0.500")
    ingredient_response = client.post(
        "/api/recipes/ingredients",
        headers=headers,
        json={
            "branch_id": branch_id,
            "inventory_item_id": inventory["id"],
            "sku": f"RI-{uuid.uuid4().hex[:8]}",
            "name_lo": "ວັດຖຸດິບສຳຮອງ",
            "name_en": "Reserved ingredient",
            "unit": "kg",
            "current_stock": "0.500",
            "reorder_level": "0",
            "cost_per_unit": "12000",
        },
    )
    assert ingredient_response.status_code == 200, ingredient_response.text
    ingredient_id = ingredient_response.json()["id"]
    recipe = client.post(
        "/api/recipes",
        headers=headers,
        json={
            "branch_id": branch_id,
            "menu_item_id": context["item"]["id"],
            "name_lo": "ສູດສຳຮອງ",
            "yield_quantity": "1",
            "items": [
                {
                    "ingredient_id": ingredient_id,
                    "quantity": "0.250",
                    "unit_cost": "12000",
                    "waste_percentage": "10",
                }
            ],
        },
    )
    assert recipe.status_code == 200, recipe.text

    first = create_order(context)
    assert first.status_code == 201, first.text
    first_order_id = first.json()["id"]
    second = create_order(context)
    assert second.status_code == 409, second.text

    with SessionLocal() as db:
        first_reservation = db.scalar(
            select(StockReservation).where(
                StockReservation.order_id == uuid.UUID(first_order_id),
                StockReservation.ingredient_id == uuid.UUID(ingredient_id),
                StockReservation.status == "reserved",
            )
        )
        assert first_reservation is not None
        assert first_reservation.quantity == Decimal("0.275")

    cancelled = client.post(
        f"/api/orders/{first_order_id}/cancel",
        headers=headers,
        json={"reason": "Reservation test cancellation"},
    )
    assert cancelled.status_code == 200, cancelled.text

    next_order = create_order(context)
    assert next_order.status_code == 201, next_order.text
    next_order_id = next_order.json()["id"]

    confirmed = client.post(
        f"/api/orders/{next_order_id}/status",
        headers=headers,
        json={"status": "confirmed", "reason": "Test completion path"},
    )
    assert confirmed.status_code == 200, confirmed.text
    sent = client.post(f"/api/orders/{next_order_id}/send-to-kitchen", headers=headers)
    assert sent.status_code == 200, sent.text
    for next_status in ("preparing", "ready", "served", "completed"):
        changed = client.post(
            f"/api/orders/{next_order_id}/status",
            headers=headers,
            json={"status": next_status, "reason": "Test completion path"},
        )
        assert changed.status_code == 200, changed.text

    with SessionLocal() as db:
        old_reservation = db.scalar(
            select(StockReservation).where(
                StockReservation.order_id == uuid.UUID(first_order_id),
                StockReservation.ingredient_id == uuid.UUID(ingredient_id),
            )
        )
        used_reservation = db.scalar(
            select(StockReservation).where(
                StockReservation.order_id == uuid.UUID(next_order_id),
                StockReservation.ingredient_id == uuid.UUID(ingredient_id),
            )
        )
        inventory_row = db.get(InventoryItem, uuid.UUID(inventory["id"]))
        completion_record = db.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.scope == "stock-deduction",
                IdempotencyRecord.operation_key == f"order-fulfilled:{next_order_id}",
            )
        )
        assert old_reservation is not None and old_reservation.status == "released"
        assert used_reservation is not None and used_reservation.status == "consumed"
        assert inventory_row is not None and inventory_row.current_stock == Decimal("0.225")
        assert completion_record is not None


def test_barcode_lookup_inventory_export_and_purchasing_summary_filters():
    headers = login_headers()
    context = create_pos_context(headers)
    branch_id = context["branch"]["id"]
    barcode = f"BC-{uuid.uuid4().hex[:10]}"
    item = create_inventory_item(
        headers,
        branch_id,
        f"SKU-{uuid.uuid4().hex[:8]}",
        "3.125",
        barcode,
    )
    ingredient = client.post(
        "/api/recipes/ingredients",
        headers=headers,
        json={
            "branch_id": branch_id,
            "inventory_item_id": item["id"],
            "sku": f"PI-{uuid.uuid4().hex[:8]}",
            "name_lo": "ວັດຖຸຈັດຊື້",
            "unit": "kg",
            "current_stock": "0",
            "reorder_level": "0",
            "cost_per_unit": "0",
        },
    )
    assert ingredient.status_code == 200, ingredient.text
    by_barcode = client.get(
        "/api/inventory/lookup",
        headers=headers,
        params={"branch_id": branch_id, "code": barcode},
    )
    by_sku = client.get(
        "/api/inventory/lookup",
        headers=headers,
        params={"branch_id": branch_id, "code": item["sku"]},
    )
    assert by_barcode.status_code == 200 and by_barcode.json()["id"] == item["id"]
    assert by_sku.status_code == 200 and by_sku.json()["id"] == item["id"]

    exported = client.get(
        "/api/inventory/export",
        headers=headers,
        params={"branch_id": branch_id},
    )
    assert exported.status_code == 200
    assert barcode.upper() in exported.text
    assert "text/csv" in exported.headers["content-type"]

    supplier = client.post(
        "/api/purchasing/suppliers",
        headers=headers,
        json={"name": f"Supplier {uuid.uuid4().hex[:6]}"},
    )
    assert supplier.status_code == 201, supplier.text
    purchase = client.post(
        "/api/purchasing/orders",
        headers=headers,
        json={
            "branch_id": branch_id,
            "supplier_id": supplier.json()["id"],
            "items": [
                {"inventory_item_id": item["id"], "quantity": "1.250", "unit_cost": "14000.40"}
            ],
        },
    )
    assert purchase.status_code == 201, purchase.text

    report = client.get(
        "/api/purchasing/reports/summary",
        headers=headers,
        params={
            "branch_id": branch_id,
            "supplier_id": supplier.json()["id"],
            "date_from": date.today().isoformat(),
            "date_to": date.today().isoformat(),
            "status_filter": "ordered",
        },
    )
    assert report.status_code == 200, report.text
    assert report.json()["order_count"] == 1
    assert report.json()["total_amount"] == "17500.50"
    assert report.json()["by_status"][0]["key"] == "ordered"
    assert report.json()["by_supplier"][0]["label"] == supplier.json()["name"]

    received = client.post(f"/api/purchasing/orders/{purchase.json()['id']}/receive", headers=headers)
    assert received.status_code == 200, received.text
    with SessionLocal() as db:
        inventory_row = db.get(InventoryItem, uuid.UUID(item["id"]))
        ingredient_row = db.get(Ingredient, uuid.UUID(ingredient.json()["id"]))
        assert inventory_row is not None and inventory_row.current_stock == Decimal("4.375")
        assert ingredient_row is not None and ingredient_row.current_stock == Decimal("4.375")
