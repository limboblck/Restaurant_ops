import os
import uuid

from dotenv import load_dotenv
from fastapi.testclient import TestClient

load_dotenv()

from app.main import app

client = TestClient(app)
ADMIN_PASSWORD = os.environ["SEED_ADMIN_PASSWORD"]


def login_headers(email: str = "admin@example.com", password: str = ADMIN_PASSWORD):
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_branch(headers, restaurant_id: str, prefix: str):
    response = client.post(
        "/api/branches",
        headers=headers,
        json={
            "restaurant_id": restaurant_id,
            "name": f"{prefix} {uuid.uuid4().hex[:6]}",
            "code": f"P{uuid.uuid4().hex[:8]}",
        },
    )
    assert response.status_code == 201
    return response.json()


def create_pos_context(headers=None):
    headers = headers or login_headers()
    restaurant_id = client.get("/api/restaurants/current", headers=headers).json()["id"]
    branch = create_branch(headers, restaurant_id, "POS")
    category = client.post(
        "/api/menu/categories",
        headers=headers,
        json={"name_lo": "ອາຫານທົດສອບ", "name_en": f"POS {uuid.uuid4().hex[:6]}"},
    )
    assert category.status_code == 201
    group = client.post(
        "/api/menu/modifier-groups",
        headers=headers,
        json={
            "name_lo": "ເພີ່ມເຕີມ",
            "name_en": f"Extras {uuid.uuid4().hex[:6]}",
            "min_selection": 1,
            "max_selection": 2,
        },
    )
    assert group.status_code == 201
    modifier = client.post(
        f"/api/menu/modifier-groups/{group.json()['id']}/options",
        headers=headers,
        json={"name_lo": "ເພີ່ມຊີດ", "name_en": "Extra cheese", "price_delta": "500"},
    )
    assert modifier.status_code == 201
    item = client.post(
        "/api/menu/items",
        headers=headers,
        json={
            "category_id": category.json()["id"],
            "name_lo": "ເຂົ້າຜັດ",
            "name_en": f"Fried rice {uuid.uuid4().hex[:4]}",
            "description_lo": "ເຂົ້າຜັດສົດໃໝ່",
            "description_en": "Fresh fried rice",
            "price": "10000",
            "modifier_group_ids": [group.json()["id"]],
        },
    )
    assert item.status_code == 201
    area = client.post(
        "/api/table-areas",
        headers=headers,
        json={
            "branch_id": branch["id"],
            "floor_name_lo": "ຊັ້ນທົດສອບ",
            "floor_name_en": f"Floor {uuid.uuid4().hex[:6]}",
            "name_lo": "ພື້ນທີ່ທົດສອບ",
            "name_en": f"Area {uuid.uuid4().hex[:6]}",
        },
    )
    assert area.status_code == 201
    tables = []
    for number in ("01", "02"):
        table = client.post(
            "/api/tables",
            headers=headers,
            json={
                "branch_id": branch["id"],
                "area_id": area.json()["id"],
                "table_number": number,
                "capacity": 4,
            },
        )
        assert table.status_code == 201
        tables.append(table.json())
    return {
        "headers": headers,
        "restaurant_id": restaurant_id,
        "branch": branch,
        "category": category.json(),
        "group": group.json(),
        "modifier": modifier.json(),
        "item": item.json(),
        "area": area.json(),
        "tables": tables,
    }


def order_payload(context, order_type="takeaway", **overrides):
    payload = {
        "branch_id": context["branch"]["id"],
        "order_type": order_type,
        "items": [
            {
                "menu_item_id": context["item"]["id"],
                "quantity": 1,
                "modifier_options": [
                    {"modifier_option_id": context["modifier"]["id"], "quantity": 1}
                ],
            }
        ],
    }
    payload.update(overrides)
    return payload


def create_order(context, payload=None, key=None):
    return client.post(
        "/api/orders",
        headers={
            **context["headers"],
            "Idempotency-Key": key or uuid.uuid4().hex,
        },
        json=payload or order_payload(context),
    )


def test_dine_in_order_reuses_table_session_and_transfer_preserves_link():
    context = create_pos_context()
    table, target = context["tables"]
    payload = order_payload(
        context,
        "dine_in",
        table_id=table["id"],
        party_size=3,
        customer_name="ທ່ານ ຄຳ",
    )
    created = create_order(context, payload)
    assert created.status_code == 201, created.text
    first = created.json()
    assert first["table_session_id"]
    assert first["payment_status"] == "unpaid"
    assert first["status"] == "draft"

    next_order = create_order(
        context,
        order_payload(
            context,
            "dine_in",
            table_id=table["id"],
            table_session_id=first["table_session_id"],
        ),
    )
    assert next_order.status_code == 201, next_order.text
    assert next_order.json()["table_session_id"] == first["table_session_id"]

    table_state = client.get(f"/api/tables/{table['id']}", headers=context["headers"]).json()
    assert table_state["active_session"]["id"] == first["table_session_id"]
    assert table_state["active_session"]["active_order"]["order_number"] == next_order.json()["order_number"]

    transferred = client.post(
        f"/api/table-sessions/{first['table_session_id']}/transfer",
        headers=context["headers"],
        json={"target_table_id": target["id"]},
    )
    assert transferred.status_code == 200, transferred.text
    assert transferred.json()["id"] == first["table_session_id"]
    assert transferred.json()["table_id"] == target["id"]
    moved = client.get(f"/api/tables/{target['id']}", headers=context["headers"]).json()
    assert moved["active_session"]["id"] == first["table_session_id"]
    assert moved["active_session"]["active_order"]["order_number"] == next_order.json()["order_number"]


def test_delivery_totals_modifier_snapshots_and_revision_history():
    context = create_pos_context()
    branch = context["branch"]
    settings = client.patch(
        f"/api/orders/branches/{branch['id']}/settings",
        headers=context["headers"],
        json={"tax_rate": "10", "service_charge_rate": "5"},
    )
    assert settings.status_code == 200, settings.text

    item = context["item"]
    branch_price = client.put(
        f"/api/menu/items/{item['id']}/branches/{branch['id']}",
        headers=context["headers"],
        json={"price_override": "10000", "is_available": True},
    )
    assert branch_price.status_code == 200

    payload = order_payload(
        context,
        "delivery",
        customer_name="Delivery Guest",
        customer_phone="02012345678",
        delivery_address="Vientiane, Laos",
        delivery_instructions="Call on arrival",
        delivery_fee="3000",
        order_discount="500",
    )
    payload["items"][0].update(quantity=2, item_discount_amount="1000")
    missing_modifier = {**payload, "items": [{**payload["items"][0], "modifier_options": []}]}
    assert create_order(context, missing_modifier).status_code == 422
    unavailable = client.put(
        f"/api/menu/items/{item['id']}/branches/{branch['id']}",
        headers=context["headers"],
        json={"is_available": False},
    )
    assert unavailable.status_code == 200
    assert create_order(context, payload).status_code == 422
    available = client.put(
        f"/api/menu/items/{item['id']}/branches/{branch['id']}",
        headers=context["headers"],
        json={"is_available": True},
    )
    assert available.status_code == 200
    oversized_item = client.post(
        "/api/menu/items",
        headers=context["headers"],
        json={
            "category_id": context["category"]["id"],
            "name_lo": "ເມນູລາຄາສູງ",
            "name_en": f"High value {uuid.uuid4().hex[:5]}",
            "price": "9999999999.99",
        },
    )
    assert oversized_item.status_code == 201
    oversized_payload = order_payload(context)
    oversized_payload["items"] = [{"menu_item_id": oversized_item.json()["id"], "quantity": 2}]
    assert create_order(context, oversized_payload).status_code == 422
    invalid_address = {
        **payload,
        "delivery_address": "   ",
    }
    assert create_order(context, invalid_address).status_code == 422
    created = create_order(context, payload)
    assert created.status_code == 201, created.text
    order = created.json()
    assert order["subtotal"] == "21000.00"
    assert order["item_discount_total"] == "1000.00"
    assert order["service_charge"] == "975.00"
    assert order["tax_amount"] == "2047.50"
    assert order["delivery_fee"] == "3000.00"
    assert order["grand_total"] == "25522.50"
    original = order["items"][0]
    assert original["unit_price"] == "10000.00"
    assert original["modifiers"][0]["unit_price"] == "500.00"

    changed_menu_item = client.patch(
        f"/api/menu/items/{item['id']}",
        headers=context["headers"],
        json={"name_en": "Renamed fried rice", "price": "25000"},
    )
    assert changed_menu_item.status_code == 200, changed_menu_item.text

    updated = client.put(
        f"/api/orders/{order['id']}",
        headers=context["headers"],
        json={
            "items": [
                {
                    "order_item_id": original["id"],
                    "menu_item_id": item["id"],
                    "quantity": 3,
                    "modifier_options": [
                        {"modifier_option_id": context["modifier"]["id"], "quantity": 1}
                    ],
                    "notes": "Less spicy",
                    "item_discount_amount": "1000",
                }
            ],
            "edit_reason": "Customer increased quantity",
        },
    )
    assert updated.status_code == 200, updated.text
    revised = updated.json()
    assert revised["revision_number"] == 2
    assert revised["subtotal"] == "31500.00"
    assert revised["service_charge"] == "1500.00"
    assert revised["tax_amount"] == "3150.00"
    assert revised["grand_total"] == "37650.00"
    old_line = next(line for line in revised["items"] if line["id"] == original["id"])
    new_line = next(line for line in revised["items"] if line["is_active"])
    assert old_line["is_active"] is False
    assert new_line["replaces_item_id"] == original["id"]
    assert new_line["name_en_snapshot"] == original["name_en_snapshot"]
    assert new_line["unit_price"] == "10000.00"
    assert new_line["modifiers"][0]["unit_price"] == "500.00"
    history = client.get(
        f"/api/orders/{order['id']}/edit-history",
        headers=context["headers"],
    )
    assert history.status_code == 200
    assert history.json()[0]["reason"] == "Customer increased quantity"


def test_takeaway_hold_resume_idempotency_cancel_and_status_validation():
    context = create_pos_context()
    payload = order_payload(
        context,
        "takeaway",
        customer_name="Pickup Guest",
        customer_phone="02098765432",
        pickup_notes="No utensils",
    )
    key = uuid.uuid4().hex
    created = create_order(context, payload, key)
    assert created.status_code == 201, created.text
    order = created.json()

    replay = create_order(context, payload, key)
    assert replay.status_code == 200
    assert replay.json()["id"] == order["id"]
    changed_payload = {**payload, "customer_name": "Different Guest"}
    assert create_order(context, changed_payload, key).status_code == 409

    held = client.post(
        f"/api/orders/{order['id']}/hold",
        headers=context["headers"],
        json={"reason": "Waiting for customer"},
    )
    assert held.status_code == 200, held.text
    assert held.json()["is_held"] is True
    assert client.put(
        f"/api/orders/{order['id']}",
        headers=context["headers"],
        json={"customer_name": "Cannot edit while held"},
    ).status_code == 409
    resumed = client.post(f"/api/orders/{order['id']}/resume", headers=context["headers"])
    assert resumed.status_code == 200
    assert resumed.json()["is_held"] is False

    invalid_transition = client.post(
        f"/api/orders/{order['id']}/status",
        headers=context["headers"],
        json={"status": "ready"},
    )
    assert invalid_transition.status_code == 409
    confirmed = client.post(
        f"/api/orders/{order['id']}/status",
        headers=context["headers"],
        json={"status": "confirmed"},
    )
    assert confirmed.status_code == 200
    assert client.post(
        f"/api/orders/{order['id']}/status",
        headers=context["headers"],
        json={"status": "ready"},
    ).status_code == 409

    assert client.post(
        f"/api/orders/{order['id']}/cancel",
        headers=context["headers"],
        json={"reason": "   "},
    ).status_code == 422
    cancelled = client.post(
        f"/api/orders/{order['id']}/cancel",
        headers=context["headers"],
        json={"reason": "Customer changed their mind"},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["payment_status"] == "unpaid"
    assert cancelled.json()["cancellation_reason"] == "Customer changed their mind"
    assert cancelled.json()["status_history"][-1]["to_status"] == "cancelled"


def test_kitchen_batches_only_new_or_changed_items_by_station():
    context = create_pos_context()
    headers = context["headers"]
    branch_id = context["branch"]["id"]
    second_item = client.post(
        "/api/menu/items",
        headers=headers,
        json={
            "category_id": context["category"]["id"],
            "name_lo": "ຕຳໝາກຫຸ່ງ",
            "name_en": f"Papaya salad {uuid.uuid4().hex[:4]}",
            "price": "8000",
        },
    )
    assert second_item.status_code == 201, second_item.text
    stations = []
    for name in ("Hot", "Cold"):
        station = client.post(
            "/api/orders/kitchen-stations",
            headers=headers,
            json={
                "branch_id": branch_id,
                "name_lo": name,
                "name_en": f"{name} {uuid.uuid4().hex[:5]}",
            },
        )
        assert station.status_code == 201, station.text
        stations.append(station.json())
    assert client.put(
        f"/api/orders/menu-items/{context['item']['id']}/station",
        headers=headers,
        json={"branch_id": branch_id, "station_id": stations[0]["id"]},
    ).status_code == 200
    assert client.put(
        f"/api/orders/menu-items/{second_item.json()['id']}/station",
        headers=headers,
        json={"branch_id": branch_id, "station_id": stations[1]["id"]},
    ).status_code == 200

    payload = order_payload(context)
    payload["items"].append({"menu_item_id": second_item.json()["id"], "quantity": 1})
    created = create_order(context, payload)
    assert created.status_code == 201, created.text
    order = created.json()
    first_submission = client.post(
        f"/api/orders/{order['id']}/send-to-kitchen",
        headers=headers,
    )
    assert first_submission.status_code == 200, first_submission.text
    assert len(first_submission.json()) == 2
    assert {ticket["station_id"] for ticket in first_submission.json()} == {
        station["id"] for station in stations
    }
    repeated = client.post(
        f"/api/orders/{order['id']}/send-to-kitchen",
        headers=headers,
    )
    assert repeated.status_code == 200
    assert len(repeated.json()) == 2

    submitted_item = next(line for line in order["items"] if line["menu_item_id"] == context["item"]["id"])
    submitted_second_item = next(
        line for line in order["items"] if line["menu_item_id"] == second_item.json()["id"]
    )
    updated = client.put(
        f"/api/orders/{order['id']}",
        headers=headers,
        json={
            "items": [
                {
                    "order_item_id": submitted_item["id"],
                    "menu_item_id": context["item"]["id"],
                    "quantity": 2,
                    "modifier_options": [
                        {"modifier_option_id": context["modifier"]["id"], "quantity": 1}
                    ],
                },
                {
                    "order_item_id": submitted_second_item["id"],
                    "menu_item_id": second_item.json()["id"],
                    "quantity": 1,
                },
            ]
        },
    )
    assert updated.status_code == 200, updated.text
    resent = client.post(
        f"/api/orders/{order['id']}/send-to-kitchen",
        headers=headers,
    )
    assert resent.status_code == 200, resent.text
    tickets = client.get(
        f"/api/orders/{order['id']}/kitchen-tickets",
        headers=headers,
    ).json()
    assert len(tickets) == 3
    revision_ticket = next(ticket for ticket in tickets if ticket["submission_number"] == 2)
    assert {entry["action"] for entry in revision_ticket["items"]} == {"add", "void"}
    assert {entry["quantity"] for entry in revision_ticket["items"]} == {1, 2}
    for next_status in ("preparing", "ready", "served", "completed"):
        changed = client.post(
            f"/api/orders/{order['id']}/status",
            headers=headers,
            json={"status": next_status},
        )
        assert changed.status_code == 200, changed.text
    assert changed.json()["payment_status"] == "unpaid"
    assert changed.json()["status"] == "completed"


def test_branch_scope_and_transaction_rollback(monkeypatch):
    admin = login_headers()
    context = create_pos_context(admin)
    other_branch = create_branch(admin, context["restaurant_id"], "POS private")
    foreign_order = create_order(
        {**context, "branch": other_branch},
        order_payload({**context, "branch": other_branch}),
    )
    assert foreign_order.status_code == 201, foreign_order.text

    role = client.post(
        "/api/roles",
        headers=admin,
        json={
            "name": f"POS Scope {uuid.uuid4().hex[:8]}",
            "permission_codes": ["orders.view", "orders.manage"],
        },
    )
    assert role.status_code == 201, role.text
    user = client.post(
        "/api/users",
        headers=admin,
        json={
            "restaurant_id": context["restaurant_id"],
            "full_name": "POS Scoped User",
            "email": f"pos-scope-{uuid.uuid4().hex[:8]}@example.com",
            "password": "ScopedPos123!",
            "role_ids": [role.json()["id"]],
            "branch_ids": [context["branch"]["id"]],
        },
    )
    assert user.status_code == 201, user.text
    scoped_headers = login_headers(user.json()["email"], "ScopedPos123!")
    assert client.get(
        f"/api/orders?branch_id={other_branch['id']}",
        headers=scoped_headers,
    ).status_code == 404
    assert client.get(
        f"/api/orders/{foreign_order.json()['id']}",
        headers=scoped_headers,
    ).status_code == 404
    denied_create = client.post(
        "/api/orders",
        headers={**scoped_headers, "Idempotency-Key": uuid.uuid4().hex},
        json=order_payload({**context, "branch": other_branch}),
    )
    assert denied_create.status_code == 404

    rollback_table = context["tables"][0]
    rollback_payload = order_payload(
        context,
        "dine_in",
        table_id=rollback_table["id"],
        party_size=2,
    )
    import app.routers.orders as order_router

    def fail_after_table_session(*args, **kwargs):
        raise RuntimeError("Injected order item persistence failure")

    monkeypatch.setattr(order_router, "persist_line", fail_after_table_session)
    failing_client = TestClient(app, raise_server_exceptions=False)
    failed = failing_client.post(
        "/api/orders",
        headers={**admin, "Idempotency-Key": uuid.uuid4().hex},
        json=rollback_payload,
    )
    assert failed.status_code == 500
    state = client.get(f"/api/tables/{rollback_table['id']}", headers=admin)
    assert state.status_code == 200
    assert state.json()["status"] == "available"
    assert state.json()["active_session"] is None
