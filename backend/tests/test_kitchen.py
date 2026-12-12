import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import update

from app.database import SessionLocal
from app.models import KitchenTicket
from test_orders import (
    client,
    create_order,
    create_pos_context,
    login_headers,
    order_payload,
)


def create_kitchen_station(headers, branch_id: str, suffix: str):
    response = client.post(
        "/api/kitchen/stations",
        headers=headers,
        json={
            "branch_id": branch_id,
            "name_lo": f"ສະຖານີ {suffix}",
            "name_en": f"Kitchen {suffix} {uuid.uuid4().hex[:5]}",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_kitchen_tickets_route_and_order_readiness_across_stations():
    context = create_pos_context()
    headers = context["headers"]
    branch_id = context["branch"]["id"]
    second_item = client.post(
        "/api/menu/items",
        headers=headers,
        json={
            "category_id": context["category"]["id"],
            "name_lo": "ຕຳໝາກຫຸ່ງ",
            "name_en": f"Papaya salad {uuid.uuid4().hex[:5]}",
            "price": "8000",
        },
    )
    assert second_item.status_code == 201, second_item.text

    hot = create_kitchen_station(headers, branch_id, "Hot")
    cold = create_kitchen_station(headers, branch_id, "Cold")
    assert client.put(
        f"/api/kitchen/stations/{hot['id']}/categories/{context['category']['id']}?branch_id={branch_id}",
        headers=headers,
    ).status_code == 200
    assert client.put(
        f"/api/kitchen/stations/{cold['id']}/menu-items/{second_item.json()['id']}?branch_id={branch_id}",
        headers=headers,
    ).status_code == 200

    payload = order_payload(context)
    payload["items"].append({"menu_item_id": second_item.json()["id"], "quantity": 1})
    created = create_order(context, payload)
    assert created.status_code == 201, created.text
    order = created.json()

    with client.websocket_connect(
        f"/api/kitchen/ws?branch_id={branch_id}",
        subprotocols=["bearer", headers["Authorization"].split(" ", 1)[1]],
    ) as kitchen_socket:
        connected = kitchen_socket.receive_json()
        assert connected["type"] == "connected"
        submitted = client.post(f"/api/orders/{order['id']}/send-to-kitchen", headers=headers)
        assert submitted.status_code == 200, submitted.text
        event = kitchen_socket.receive_json()
        assert event["type"] == "ticket.created"

    tickets_response = client.get(f"/api/kitchen/tickets?branch_id={branch_id}", headers=headers)
    assert tickets_response.status_code == 200, tickets_response.text
    tickets = tickets_response.json()
    assert len(tickets) == 2
    by_station = {ticket["station_id"]: ticket for ticket in tickets}
    assert set(by_station) == {hot["id"], cold["id"]}
    hot_ticket = by_station[hot["id"]]
    cold_ticket = by_station[cold["id"]]
    assert hot_ticket["items"][0]["name_lo_snapshot"] == context["item"]["name_lo"]
    assert hot_ticket["items"][0]["modifiers"][0]["name_en_snapshot"] == "Extra cheese"
    assert cold_ticket["items"][0]["name_lo_snapshot"] == "ຕຳໝາກຫຸ່ງ"

    invalid = client.put(
        f"/api/kitchen/tickets/{hot_ticket['id']}/status",
        headers=headers,
        json={"status": "ready"},
    )
    assert invalid.status_code == 409

    for next_status in ("preparing", "ready"):
        changed = client.put(
            f"/api/kitchen/tickets/{hot_ticket['id']}/status",
            headers=headers,
            json={"status": next_status},
        )
        assert changed.status_code == 200, changed.text
        order_status = client.get(f"/api/orders/{order['id']}", headers=headers).json()["status"]
        assert order_status == "preparing"

    cold_item_id = cold_ticket["items"][0]["id"]
    for next_status in ("acknowledged", "preparing", "ready"):
        changed = client.put(
            f"/api/kitchen/tickets/{cold_ticket['id']}/items/{cold_item_id}/status",
            headers=headers,
            json={"status": next_status},
        )
        assert changed.status_code == 200, changed.text

    refreshed_order = client.get(f"/api/orders/{order['id']}", headers=headers).json()
    assert refreshed_order["status"] == "ready"
    assert refreshed_order["payment_status"] == "unpaid"
    assert refreshed_order["status_history"][-1]["to_status"] == "ready"
    assert all(ticket["status_history"] for ticket in tickets_response.json())
    served_ticket = client.put(
        f"/api/kitchen/tickets/{cold_ticket['id']}/status",
        headers=headers,
        json={"status": "served"},
    )
    assert served_ticket.status_code == 200, served_ticket.text
    assert client.get(f"/api/orders/{order['id']}", headers=headers).json()["status"] == "ready"

    notifications = client.get(
        f"/api/kitchen/notifications?branch_id={branch_id}&unread_only=true",
        headers=headers,
    )
    assert notifications.status_code == 200, notifications.text
    kinds = {notification["kind"] for notification in notifications.json()}
    assert {"item_ready", "ticket_ready", "order_ready"} <= kinds


def test_kitchen_station_and_branch_access_are_enforced():
    admin_headers = login_headers()
    context = create_pos_context(admin_headers)
    other_branch = client.post(
        "/api/branches",
        headers=admin_headers,
        json={
            "restaurant_id": context["restaurant_id"],
            "name": f"Private kitchen {uuid.uuid4().hex[:5]}",
            "code": f"K{uuid.uuid4().hex[:7]}",
        },
    )
    assert other_branch.status_code == 201, other_branch.text
    assigned_station = create_kitchen_station(admin_headers, context["branch"]["id"], "Assigned")
    unassigned_station = create_kitchen_station(admin_headers, context["branch"]["id"], "Private")

    role = client.post(
        "/api/roles",
        headers=admin_headers,
        json={
            "name": f"Kitchen operator {uuid.uuid4().hex[:6]}",
            "permission_codes": ["kitchen.view"],
        },
    )
    assert role.status_code == 201, role.text
    created_user = client.post(
        "/api/users",
        headers=admin_headers,
        json={
            "restaurant_id": context["restaurant_id"],
            "full_name": "Kitchen Operator",
            "email": f"kitchen-{uuid.uuid4().hex[:8]}@example.com",
            "password": "StrongPass123!",
            "role_ids": [role.json()["id"]],
            "branch_ids": [context["branch"]["id"]],
        },
    )
    assert created_user.status_code == 201, created_user.text
    assigned = client.put(
        f"/api/kitchen/stations/{assigned_station['id']}/users/{created_user.json()['id']}?branch_id={context['branch']['id']}",
        headers=admin_headers,
    )
    assert assigned.status_code == 204, assigned.text
    login = client.post(
        "/api/auth/login",
        json={"email": created_user.json()["email"], "password": "StrongPass123!"},
    )
    assert login.status_code == 200
    kitchen_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    visible = client.get(
        f"/api/kitchen/stations?branch_id={context['branch']['id']}",
        headers=kitchen_headers,
    )
    assert visible.status_code == 200
    assert [station["id"] for station in visible.json()] == [assigned_station["id"]]
    denied_station = client.get(
        f"/api/kitchen/tickets?branch_id={context['branch']['id']}&station_id={unassigned_station['id']}",
        headers=kitchen_headers,
    )
    assert denied_station.status_code == 403
    denied_branch = client.get(
        f"/api/kitchen/tickets?branch_id={other_branch.json()['id']}",
        headers=kitchen_headers,
    )
    assert denied_branch.status_code == 404

    no_kitchen_role = client.post(
        "/api/roles",
        headers=admin_headers,
        json={
            "name": f"Non-kitchen {uuid.uuid4().hex[:6]}",
            "permission_codes": ["orders.view"],
        },
    )
    assert no_kitchen_role.status_code == 201
    non_kitchen_user = client.post(
        "/api/users",
        headers=admin_headers,
        json={
            "restaurant_id": context["restaurant_id"],
            "full_name": "Order Viewer",
            "email": f"viewer-{uuid.uuid4().hex[:8]}@example.com",
            "password": "StrongPass123!",
            "role_ids": [no_kitchen_role.json()["id"]],
            "branch_ids": [context["branch"]["id"]],
        },
    )
    assert non_kitchen_user.status_code == 201, non_kitchen_user.text
    no_kitchen_login = client.post(
        "/api/auth/login",
        json={"email": non_kitchen_user.json()["email"], "password": "StrongPass123!"},
    )
    assert no_kitchen_login.status_code == 200
    assert client.get(
        "/api/kitchen/context",
        headers={"Authorization": f"Bearer {no_kitchen_login.json()['access_token']}"},
    ).status_code == 403


def test_delayed_and_cancelled_ticket_notifications_are_deduplicated():
    context = create_pos_context()
    headers = context["headers"]
    branch_id = context["branch"]["id"]
    settings = client.patch(
        f"/api/kitchen/branches/{branch_id}/settings",
        headers=headers,
        json={"delay_threshold_minutes": 1},
    )
    assert settings.status_code == 200
    order_response = create_order(context)
    assert order_response.status_code == 201, order_response.text
    order = order_response.json()
    submitted = client.post(f"/api/orders/{order['id']}/send-to-kitchen", headers=headers)
    assert submitted.status_code == 200, submitted.text
    ticket_id = submitted.json()[0]["id"]

    with SessionLocal() as db:
        db.execute(
            update(KitchenTicket)
            .where(KitchenTicket.id == ticket_id)
            .values(created_at=datetime.now(timezone.utc) - timedelta(minutes=2))
        )
        db.commit()

    first_notifications = client.get(
        f"/api/kitchen/notifications?branch_id={branch_id}&unread_only=true",
        headers=headers,
    )
    assert first_notifications.status_code == 200, first_notifications.text
    delayed = [item for item in first_notifications.json() if item["kind"] == "delayed"]
    assert len(delayed) == 1
    repeated = client.get(
        f"/api/kitchen/notifications?branch_id={branch_id}&unread_only=true",
        headers=headers,
    )
    assert len([item for item in repeated.json() if item["kind"] == "delayed"]) == 1

    cancelled = client.post(
        f"/api/orders/{order['id']}/cancel",
        headers=headers,
        json={"reason": "Customer cancelled"},
    )
    assert cancelled.status_code == 200, cancelled.text
    history = client.get(f"/api/orders/{order['id']}/kitchen-tickets", headers=headers)
    assert history.status_code == 200
    void_tickets = [
        ticket
        for ticket in history.json()
        if any(item["action"] == "void" for item in ticket["items"])
    ]
    assert len(void_tickets) == 1
    void_line = next(item for item in void_tickets[0]["items"] if item["action"] == "void")
    assert void_line["status"] == "cancelled"
    assert void_line["action_reason"] == "Customer cancelled"

    kitchen_tickets = client.get(f"/api/kitchen/tickets?branch_id={branch_id}", headers=headers)
    assert kitchen_tickets.status_code == 200
    assert any(ticket["id"] == ticket_id and ticket["status"] == "cancelled" for ticket in kitchen_tickets.json())
    cancellation_notifications = [
        item
        for item in client.get(
            f"/api/kitchen/notifications?branch_id={branch_id}&unread_only=true",
            headers=headers,
        ).json()
        if item["kind"] == "order_cancelled"
    ]
    assert len(cancellation_notifications) == 1

