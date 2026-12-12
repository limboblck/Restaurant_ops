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
            "code": f"T{uuid.uuid4().hex[:8]}",
        },
    )
    assert response.status_code == 201
    return response.json()


def create_area(headers, branch_id: str, label: str):
    response = client.post(
        "/api/table-areas",
        headers=headers,
        json={
            "branch_id": branch_id,
            "floor_name_lo": "ຊັ້ນທົດສອບ",
            "floor_name_en": f"Test Floor {uuid.uuid4().hex[:6]}",
            "name_lo": label,
            "name_en": f"Area {uuid.uuid4().hex[:8]}",
        },
    )
    assert response.status_code == 201
    return response.json()


def create_table(headers, branch_id: str, area_id: str, number: str, capacity: int = 4):
    return client.post(
        "/api/tables",
        headers=headers,
        json={
            "branch_id": branch_id,
            "area_id": area_id,
            "table_number": number,
            "capacity": capacity,
        },
    )


def test_table_crud_unique_status_and_session_workflow():
    headers = login_headers()
    restaurant_id = client.get("/api/restaurants/current", headers=headers).json()["id"]
    branch = create_branch(headers, restaurant_id, "Table Workflow")
    area = create_area(headers, branch["id"], "ລານທົດສອບ")
    table_response = create_table(headers, branch["id"], area["id"], " t-01 ", capacity=4)
    assert table_response.status_code == 201
    table = table_response.json()
    assert table["table_number"] == "T-01"
    assert table["status"] == "available"
    assert table["area"]["id"] == area["id"]
    assert table["active_session"] is None

    duplicate = create_table(headers, branch["id"], area["id"], "t-01")
    assert duplicate.status_code == 409

    another_branch = create_branch(headers, restaurant_id, "Different Branch")
    another_area = create_area(headers, another_branch["id"], "ອີກສາຂາ")
    same_number_other_branch = create_table(
        headers,
        another_branch["id"],
        another_area["id"],
        "T-01",
    )
    assert same_number_other_branch.status_code == 201

    updated = client.patch(
        f"/api/tables/{table['id']}",
        headers=headers,
        json={"table_number": "T-02", "capacity": 6, "area_id": area["id"]},
    )
    assert updated.status_code == 200
    assert updated.json()["table_number"] == "T-02"
    assert updated.json()["capacity"] == 6

    branch_setting = client.patch(
        f"/api/tables/branches/{branch['id']}/settings",
        headers=headers,
        json={"cleaning_after_checkout": True},
    )
    assert branch_setting.status_code == 200
    assert branch_setting.json()["cleaning_after_checkout"] is True

    opened = client.post(
        f"/api/tables/{table['id']}/sessions",
        headers=headers,
        json={"customer_name": "ທ່ານ ຄຳ", "customer_phone": "02012345678", "party_size": 4},
    )
    assert opened.status_code == 201
    session = opened.json()
    assert session["table_id"] == table["id"]
    assert session["customer_name"] == "ທ່ານ ຄຳ"
    assert session["active_order"] is None

    duplicate_session = client.post(
        f"/api/tables/{table['id']}/sessions",
        headers=headers,
        json={"party_size": 1},
    )
    assert duplicate_session.status_code == 409
    oversized_party = client.post(
        f"/api/tables/{table['id']}/sessions",
        headers=headers,
        json={"party_size": 7},
    )
    assert oversized_party.status_code == 422
    invalid_direct_transition = client.post(
        f"/api/tables/{table['id']}/status",
        headers=headers,
        json={"status": "available"},
    )
    assert invalid_direct_transition.status_code == 409

    occupied = client.get(f"/api/tables/{table['id']}", headers=headers)
    assert occupied.status_code == 200
    assert occupied.json()["status"] == "occupied"
    assert occupied.json()["active_session"]["id"] == session["id"]

    closed = client.post(f"/api/table-sessions/{session['id']}/close", headers=headers)
    assert closed.status_code == 200
    assert closed.json()["closed_at"] is not None
    after_checkout = client.get(f"/api/tables/{table['id']}", headers=headers).json()
    assert after_checkout["status"] == "cleaning"
    assert after_checkout["active_session"] is None
    assert client.post(f"/api/table-sessions/{session['id']}/close", headers=headers).status_code == 409
    assert client.post(
        f"/api/tables/{table['id']}/sessions",
        headers=headers,
        json={"party_size": 1},
    ).status_code == 409

    cleaned = client.post(
        f"/api/tables/{table['id']}/status",
        headers=headers,
        json={"status": "available", "reason": "Cleaning completed"},
    )
    assert cleaned.status_code == 200
    assert cleaned.json()["status"] == "available"
    assert client.post(
        f"/api/tables/{table['id']}/status",
        headers=headers,
        json={"status": "cleaning"},
    ).status_code == 200
    invalid_cleaning_transition = client.post(
        f"/api/tables/{table['id']}/status",
        headers=headers,
        json={"status": "reserved"},
    )
    assert invalid_cleaning_transition.status_code == 409
    assert client.post(
        f"/api/tables/{table['id']}/status",
        headers=headers,
        json={"status": "available"},
    ).status_code == 200
    assert len(client.get(f"/api/tables/{table['id']}/status-history", headers=headers).json()) >= 5

    deactivated = client.patch(
        f"/api/tables/{table['id']}",
        headers=headers,
        json={"is_active": False},
    )
    assert deactivated.status_code == 200
    default_list = client.get(
        f"/api/tables?branch_id={branch['id']}",
        headers=headers,
    )
    assert table["id"] not in {entry["id"] for entry in default_list.json()}
    include_inactive = client.get(
        f"/api/tables?branch_id={branch['id']}&include_inactive=true",
        headers=headers,
    )
    assert table["id"] in {entry["id"] for entry in include_inactive.json()}
    reactivated = client.patch(
        f"/api/tables/{table['id']}",
        headers=headers,
        json={"is_active": True},
    )
    assert reactivated.status_code == 200

    assert client.delete(f"/api/table-areas/{area['id']}", headers=headers).status_code == 409


def test_table_reservation_transfer_and_history_preservation():
    headers = login_headers()
    restaurant_id = client.get("/api/restaurants/current", headers=headers).json()["id"]
    branch = create_branch(headers, restaurant_id, "Transfer")
    area = create_area(headers, branch["id"], "ພື້ນທີ່ໂອນ")
    first = create_table(headers, branch["id"], area["id"], "A1").json()
    second = create_table(headers, branch["id"], area["id"], "A2").json()
    other_branch = create_branch(headers, restaurant_id, "Transfer Other")
    other_area = create_area(headers, other_branch["id"], "ຂ້າມສາຂາ")
    foreign_table = create_table(headers, other_branch["id"], other_area["id"], "A3").json()

    reserved = client.post(
        f"/api/tables/{first['id']}/status",
        headers=headers,
        json={"status": "reserved"},
    )
    assert reserved.status_code == 200
    assert reserved.json()["status"] == "reserved"
    invalid_reservation_transition = client.post(
        f"/api/tables/{first['id']}/status",
        headers=headers,
        json={"status": "cleaning"},
    )
    assert invalid_reservation_transition.status_code == 409
    assert client.post(
        f"/api/tables/{first['id']}/status",
        headers=headers,
        json={"status": "available"},
    ).status_code == 200

    opened = client.post(
        f"/api/tables/{first['id']}/sessions",
        headers=headers,
        json={"customer_name": "Transfer Guest", "party_size": 2},
    )
    assert opened.status_code == 201
    session_id = opened.json()["id"]

    transferred = client.post(
        f"/api/table-sessions/{session_id}/transfer",
        headers=headers,
        json={"target_table_id": second["id"]},
    )
    assert transferred.status_code == 200
    assert transferred.json()["id"] == session_id
    assert transferred.json()["table_id"] == second["id"]
    assert client.get(f"/api/tables/{first['id']}", headers=headers).json()["status"] == "available"
    second_state = client.get(f"/api/tables/{second['id']}", headers=headers).json()
    assert second_state["status"] == "occupied"
    assert second_state["active_session"]["id"] == session_id

    cross_branch = client.post(
        f"/api/table-sessions/{session_id}/transfer",
        headers=headers,
        json={"target_table_id": foreign_table["id"]},
    )
    assert cross_branch.status_code == 400
    history = client.get(f"/api/table-sessions/{session_id}/history", headers=headers)
    assert history.status_code == 200
    assert [entry["action"] for entry in history.json()] == ["transferred", "opened"]
    transfer_event = history.json()[0]
    assert transfer_event["from_table_id"] == first["id"]
    assert transfer_event["to_table_id"] == second["id"]

    closed = client.post(f"/api/table-sessions/{session_id}/close", headers=headers)
    assert closed.status_code == 200
    assert client.post(
        f"/api/table-sessions/{session_id}/transfer",
        headers=headers,
        json={"target_table_id": first["id"]},
    ).status_code == 409


def test_table_branch_scope_hides_and_rejects_foreign_branch():
    admin = login_headers()
    restaurant_id = client.get("/api/restaurants/current", headers=admin).json()["id"]
    branch_a = create_branch(admin, restaurant_id, "Scope A")
    branch_b = create_branch(admin, restaurant_id, "Scope B")
    area_a = create_area(admin, branch_a["id"], "ຂອບເຂດ A")
    area_b = create_area(admin, branch_b["id"], "ຂອບເຂດ B")
    table_a = create_table(admin, branch_a["id"], area_a["id"], "SCOPE-A").json()
    table_b = create_table(admin, branch_b["id"], area_b["id"], "SCOPE-B").json()

    role = client.post(
        "/api/roles",
        headers=admin,
        json={
            "name": f"Table Scope {uuid.uuid4().hex[:8]}",
            "permission_codes": ["tables.view", "tables.manage"],
        },
    )
    assert role.status_code == 201
    user = client.post(
        "/api/users",
        headers=admin,
        json={
            "restaurant_id": restaurant_id,
            "full_name": "Table Scoped User",
            "email": f"table-scope-{uuid.uuid4().hex[:8]}@example.com",
            "password": "ScopedTable123!",
            "role_ids": [role.json()["id"]],
            "branch_ids": [branch_a["id"]],
        },
    )
    assert user.status_code == 201
    scoped = login_headers(user.json()["email"], "ScopedTable123!")

    context = client.get("/api/tables/context", headers=scoped)
    assert context.status_code == 200
    assert context.json() == {"can_manage": True, "branch_scoped": True}
    branch_list = client.get("/api/tables/branches", headers=scoped)
    assert [branch["id"] for branch in branch_list.json()] == [branch_a["id"]]
    visible_tables = client.get("/api/tables", headers=scoped)
    assert table_a["id"] in {table["id"] for table in visible_tables.json()}
    assert table_b["id"] not in {table["id"] for table in visible_tables.json()}
    assert client.get(
        f"/api/tables/{table_b['id']}",
        headers=scoped,
    ).status_code == 404
    assert client.get(
        f"/api/table-areas?branch_id={branch_b['id']}",
        headers=scoped,
    ).status_code == 404
    assert client.patch(
        f"/api/tables/{table_b['id']}",
        headers=scoped,
        json={"capacity": 5},
    ).status_code == 404
    assert client.post(
        f"/api/tables/{table_b['id']}/sessions",
        headers=scoped,
        json={"party_size": 2},
    ).status_code == 404
    assert client.patch(
        f"/api/tables/branches/{branch_b['id']}/settings",
        headers=scoped,
        json={"cleaning_after_checkout": True},
    ).status_code == 404
