from datetime import datetime
from decimal import Decimal
import uuid
from zoneinfo import ZoneInfo

from app.database import SessionLocal
from app.models import Branch, Ingredient, Restaurant
from test_orders import (
    client,
    create_branch,
    create_order,
    create_pos_context,
    login_headers,
    order_payload,
)


def test_branch_tenant_isolation_across_order_stock_payment_refund_and_reports():
    admin_headers = login_headers()
    context = create_pos_context(admin_headers)
    branch_a = context["branch"]
    branch_b = create_branch(admin_headers, context["restaurant_id"], "Isolation B")

    with SessionLocal() as db:
        foreign_restaurant = Restaurant(name=f"Isolation tenant {uuid.uuid4().hex[:8]}")
        db.add(foreign_restaurant)
        db.flush()
        foreign_branch = Branch(
            restaurant_id=foreign_restaurant.id,
            name="Foreign tenant branch",
            code=f"F{uuid.uuid4().hex[:8]}",
        )
        db.add(foreign_branch)
        db.commit()
        foreign_branch_id = str(foreign_branch.id)

    ingredient_response = client.post(
        "/api/recipes/ingredients",
        headers=admin_headers,
        json={
            "branch_id": branch_a["id"],
            "sku": f"ISO-{uuid.uuid4().hex[:8]}",
            "name_lo": "ວັດຖຸດິບແຍກສາຂາ",
            "name_en": "Branch isolated ingredient",
            "unit": "kg",
            "current_stock": "1.000",
            "reorder_level": "0",
            "cost_per_unit": "12000",
        },
    )
    assert ingredient_response.status_code == 200, ingredient_response.text
    ingredient_id = ingredient_response.json()["id"]
    recipe = client.post(
        "/api/recipes",
        headers=admin_headers,
        json={
            "branch_id": branch_a["id"],
            "menu_item_id": context["item"]["id"],
            "name_lo": "ສູດສາຂາ A",
            "yield_quantity": "1",
            "items": [
                {
                    "ingredient_id": ingredient_id,
                    "quantity": "0.250",
                    "unit_cost": "12000",
                    "waste_percentage": "0",
                }
            ],
        },
    )
    assert recipe.status_code == 200, recipe.text

    role = client.post(
        "/api/roles",
        headers=admin_headers,
        json={
            "name": f"Scoped operations {uuid.uuid4().hex[:8]}",
            "permission_codes": [
                "orders.view",
                "orders.manage",
                "payments.manage",
                "inventory.view",
            ],
        },
    )
    assert role.status_code == 201, role.text
    scoped_user = client.post(
        "/api/users",
        headers=admin_headers,
        json={
            "restaurant_id": context["restaurant_id"],
            "full_name": "Branch A Operator",
            "email": f"branch-a-{uuid.uuid4().hex[:8]}@example.com",
            "password": "ScopedOps123!",
            "role_ids": [role.json()["id"]],
            "branch_ids": [branch_a["id"]],
        },
    )
    assert scoped_user.status_code == 201, scoped_user.text
    scoped_headers = login_headers(scoped_user.json()["email"], "ScopedOps123!")
    scoped_context = {**context, "headers": scoped_headers}

    branch_a_order_response = create_order(scoped_context)
    assert branch_a_order_response.status_code == 201, branch_a_order_response.text
    branch_a_order = branch_a_order_response.json()
    payment = client.post(
        f"/api/orders/{branch_a_order['id']}/pay",
        headers=scoped_headers,
        json={
            "payment_method": "QR_TRANSFER",
            "amount_received": branch_a_order["grand_total"],
        },
    )
    assert payment.status_code == 201, payment.text
    refund_key = f"scope-refund-{uuid.uuid4().hex}"
    refund = client.post(
        f"/api/refunds/orders/{branch_a_order['id']}",
        headers={**scoped_headers, "Idempotency-Key": refund_key},
        json={"amount": "1000", "reason": "Isolation flow", "items": []},
    )
    assert refund.status_code == 200, refund.text

    branch_b_context = {**context, "branch": branch_b}
    branch_b_order_response = create_order(
        branch_b_context,
        order_payload(branch_b_context),
    )
    assert branch_b_order_response.status_code == 201, branch_b_order_response.text
    branch_b_order = branch_b_order_response.json()
    branch_b_payment = client.post(
        f"/api/orders/{branch_b_order['id']}/pay",
        headers=admin_headers,
        json={
            "payment_method": "CARD",
            "amount_received": branch_b_order["grand_total"],
        },
    )
    assert branch_b_payment.status_code == 201, branch_b_payment.text

    customer = client.post(
        "/api/customers",
        headers=admin_headers,
        json={
            "full_name": "Branch scoped delivery customer",
            "phone": f"020{uuid.uuid4().hex[:8]}",
        },
    )
    assert customer.status_code == 201, customer.text
    customer_id = customer.json()["id"]
    address_ids = {}
    for label, branch_id in (("a", branch_a["id"]), ("b", branch_b["id"]), ("unassigned", None)):
        address = client.post(
            "/api/delivery-addresses",
            headers=admin_headers,
            json={
                "branch_id": branch_id,
                "customer_id": customer_id,
                "address_line1": f"Address {label}",
            },
        )
        assert address.status_code == 200, address.text
        address_ids[label] = address.json()["id"]

    daily = datetime.now(ZoneInfo("Asia/Vientiane")).date().isoformat()
    sales = client.get(
        "/api/reports/sales",
        headers=scoped_headers,
        params={"branch_id": branch_a["id"], "period": "daily", "date": daily},
    )
    assert sales.status_code == 200, sales.text
    assert sales.json()["total_orders"] == 1
    assert sales.json()["refund_summary"]["total_amount"] == "1000.00"
    pnl = client.get(
        "/api/reports/profit-loss",
        headers=scoped_headers,
        params={"branch_id": branch_a["id"], "period": "daily", "date": daily},
    )
    assert pnl.status_code == 200, pnl.text
    assert pnl.json()["cost_of_goods_sold"] == "3000.00"

    visible_addresses = client.get(
        f"/api/delivery-addresses/customers/{customer_id}",
        headers=scoped_headers,
    )
    assert visible_addresses.status_code == 200, visible_addresses.text
    assert [row["id"] for row in visible_addresses.json()] == [address_ids["a"]]

    visible_ingredients = client.get(
        "/api/recipes/ingredients",
        headers=scoped_headers,
        params={"branch_id": branch_a["id"]},
    )
    assert visible_ingredients.status_code == 200, visible_ingredients.text
    assert [row["id"] for row in visible_ingredients.json()] == [ingredient_id]
    with SessionLocal() as db:
        ingredient = db.get(Ingredient, uuid.UUID(ingredient_id))
        assert ingredient is not None
        assert ingredient.current_stock == Decimal("0.750")

    assert client.get(
        f"/api/orders/{branch_b_order['id']}",
        headers=scoped_headers,
    ).status_code == 404
    assert client.get(
        "/api/reports/sales",
        headers=scoped_headers,
        params={"branch_id": branch_b["id"], "period": "daily", "date": daily},
    ).status_code == 404
    assert client.get(
        "/api/inventory",
        headers=scoped_headers,
        params={"branch_id": branch_b["id"]},
    ).status_code == 403
    assert client.post(
        f"/api/orders/{branch_b_order['id']}/pay",
        headers=scoped_headers,
        json={
            "payment_method": "CARD",
            "amount_received": branch_b_order["grand_total"],
        },
    ).status_code == 404
    assert client.get(
        "/api/reports/sales",
        headers=scoped_headers,
        params={"branch_id": foreign_branch_id, "period": "daily", "date": daily},
    ).status_code == 404
    assert client.post(
        "/api/orders",
        headers={**scoped_headers, "Idempotency-Key": uuid.uuid4().hex},
        json=order_payload({**context, "branch": branch_b}),
    ).status_code == 404
    assert client.post(
        f"/api/refunds/orders/{branch_b_order['id']}",
        headers={**scoped_headers, "Idempotency-Key": f"denied-{uuid.uuid4().hex}"},
        json={"amount": "100", "reason": "Out of scope", "items": []},
    ).status_code == 403
    global_addresses = client.get(
        f"/api/delivery-addresses/customers/{customer_id}",
        headers=login_headers(),
    )
    assert global_addresses.status_code == 200, global_addresses.text
    assert {row["id"] for row in global_addresses.json()} == set(address_ids.values())
