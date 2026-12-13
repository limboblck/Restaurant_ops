import uuid

from sqlalchemy import select

from app.models import IdempotencyRecord, Ingredient
from app.routers.inventory import InventoryItem, StockReservation
from app.database import SessionLocal
from test_orders import client, create_order, create_pos_context, login_headers, order_payload


def test_recipe_stock_deduction_is_idempotent_and_auditable():
    headers = login_headers()
    context = create_pos_context(headers)
    branch_id = context["branch"]["id"]

    inventory = client.post(
        "/api/inventory",
        headers=headers,
        json={
            "branch_id": branch_id,
            "sku": f"ING-{uuid.uuid4().hex[:8]}",
            "name_lo": "ເນື້ອສັດທົດສອບ",
            "name_en": "Test Meat",
            "category": "food",
            "unit": "kg",
            "current_stock": "10",
            "reorder_level": "1",
            "unit_cost": "50000",
        },
    )
    assert inventory.status_code == 201, inventory.text

    ingredient = client.post(
        "/api/recipes/ingredients",
        headers=headers,
        json={
            "branch_id": branch_id,
            "inventory_item_id": inventory.json()["id"],
            "sku": f"RC-{uuid.uuid4().hex[:8]}",
            "name_lo": "ເນື້ອສັດ",
            "name_en": "Test Meat Ingredient",
            "unit": "kg",
            "current_stock": "10",
            "reorder_level": "1",
            "cost_per_unit": "50000",
        },
    )
    assert ingredient.status_code == 200, ingredient.text

    recipe = client.post(
        "/api/recipes",
        headers=headers,
        json={
            "branch_id": branch_id,
            "menu_item_id": context["item"]["id"],
            "name_lo": "ສູດເຂົ້າຜັດ",
            "name_en": "Fried Rice Recipe",
            "yield_quantity": "1",
            "items": [
                {
                    "ingredient_id": ingredient.json()["id"],
                    "quantity": "0.250",
                    "unit_cost": "50000",
                    "waste_percentage": "10",
                }
            ],
        },
    )
    assert recipe.status_code == 200, recipe.text

    order_response = create_order(context)
    assert order_response.status_code == 201, order_response.text
    order = order_response.json()

    payment_key = f"payment-{uuid.uuid4().hex}"
    first = client.post(
        f"/api/orders/{order['id']}/pay",
        headers={**headers, "Idempotency-Key": payment_key},
        json={
            "payment_method": "CASH",
            "amount_received": "10500",
            "close_table_session": True,
        },
    )
    assert first.status_code == 201, first.text

    second = client.post(
        f"/api/orders/{order['id']}/pay",
        headers={**headers, "Idempotency-Key": payment_key},
        json={
            "payment_method": "CASH",
            "amount_received": "10500",
            "close_table_session": True,
        },
    )
    assert second.status_code == 201, second.text
    assert second.json()["id"] == first.json()["id"]

    with SessionLocal() as db:
        ingredient_row = db.get(Ingredient, uuid.UUID(ingredient.json()["id"]))
        inventory_row = db.get(InventoryItem, uuid.UUID(inventory.json()["id"]))
        stock_record = db.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.scope == "stock-deduction"
            )
        )
        reservation = db.scalar(
            select(StockReservation).where(
                StockReservation.order_id == uuid.UUID(order["id"]),
                StockReservation.ingredient_id == uuid.UUID(ingredient.json()["id"]),
            )
        )
        assert ingredient_row is not None
        assert inventory_row is not None
        assert stock_record is not None
        assert reservation is not None and reservation.status == "consumed"
        assert float(ingredient_row.current_stock) == 9.725
        assert float(inventory_row.current_stock) == 9.725


def test_cash_shift_open_transaction_close_and_reconciliation():
    headers = login_headers()
    context = create_pos_context(headers)
    branch_id = context["branch"]["id"]

    opened = client.post(
        "/api/cash/shifts/open",
        headers={**headers, "Idempotency-Key": f"shift-{uuid.uuid4().hex}"},
        json={"branch_id": branch_id, "opening_cash": "100000", "opening_note": "Morning float"},
    )
    assert opened.status_code == 200, opened.text
    shift = opened.json()

    transaction = client.post(
        f"/api/cash/shifts/{shift['id']}/transaction",
        headers={**headers, "Idempotency-Key": f"cash-{uuid.uuid4().hex}"},
        json={"transaction_type": "cash_in", "direction": "in", "amount": "25000", "reason": "Change fund"},
    )
    assert transaction.status_code == 200, transaction.text

    closed = client.post(
        f"/api/cash/shifts/{shift['id']}/close",
        headers=headers,
        json={"counted_cash": "125000", "closing_note": "Closing count"},
    )
    assert closed.status_code == 200, closed.text
    body = closed.json()
    assert float(body["reconciliation"]["expected_cash"]) == 125000.0
    assert float(body["reconciliation"]["variance_cash"]) == 0.0


def test_refund_is_idempotent_and_tracks_partial_status():
    headers = login_headers()
    context = create_pos_context(headers)
    order_response = create_order(context)
    assert order_response.status_code == 201, order_response.text
    order = order_response.json()

    payment = client.post(
        f"/api/orders/{order['id']}/pay",
        headers=headers,
        json={"payment_method": "QR_TRANSFER", "amount_received": "10500", "close_table_session": True},
    )
    assert payment.status_code == 201, payment.text

    refund_key = f"refund-{uuid.uuid4().hex}"
    refund_payload = {
        "amount": "5000",
        "reason": "Customer requested a partial refund",
        "items": [],
    }
    first = client.post(
        f"/api/refunds/orders/{order['id']}",
        headers={**headers, "Idempotency-Key": refund_key},
        json=refund_payload,
    )
    assert first.status_code == 200, first.text
    second = client.post(
        f"/api/refunds/orders/{order['id']}",
        headers={**headers, "Idempotency-Key": refund_key},
        json=refund_payload,
    )
    assert second.status_code == 200, second.text
    assert second.json()["id"] == first.json()["id"]

    refreshed = client.get(f"/api/orders/{order['id']}", headers=headers)
    assert refreshed.status_code == 200
    assert refreshed.json()["payment_status"] == "partially_refunded"


def test_delivery_address_is_linked_to_customer_and_order():
    headers = login_headers()
    context = create_pos_context(headers)

    customer = client.post(
        "/api/customers",
        headers=headers,
        json={
            "full_name": "Delivery Test",
            "phone": f"020{uuid.uuid4().hex[:8]}",
        },
    )
    assert customer.status_code == 201, customer.text

    order_response = create_order(
        context,
        order_payload(
            context,
            "delivery",
            customer_name="Delivery Test",
            customer_phone=customer.json()["phone"],
            delivery_address="Vientiane Test Address",
        ),
    )
    assert order_response.status_code == 201, order_response.text
    order = order_response.json()

    address = client.post(
        "/api/delivery-addresses",
        headers=headers,
        json={
            "branch_id": context["branch"]["id"],
            "customer_id": customer.json()["id"],
            "order_id": order["id"],
            "recipient_name": "Delivery Test",
            "phone": customer.json()["phone"],
            "address_line1": "Vientiane Test Address",
            "province": "Vientiane",
            "is_default": True,
        },
    )
    assert address.status_code == 200, address.text
    assert address.json()["order_id"] == order["id"]
