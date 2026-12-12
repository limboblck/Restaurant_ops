import io
import os
import uuid

from dotenv import load_dotenv
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

load_dotenv()

from app.database import SessionLocal
from app.main import app
from app.models import AuditLog

client = TestClient(app)
ADMIN_PASSWORD = os.environ["SEED_ADMIN_PASSWORD"]


def admin_headers():
    response = client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": ADMIN_PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_menu_category_item_modifier_and_branch_workflow():
    headers = admin_headers()
    category_response = client.post(
        "/api/menu/categories",
        headers=headers,
        json={
            "name_lo": "  ອາຫານທົດສອບ ",
            "name_en": f"Test menu {uuid.uuid4().hex[:8]}",
            "sort_order": 5,
        },
    )
    assert category_response.status_code == 201
    category = category_response.json()
    assert category["name_lo"] == "ອາຫານທົດສອບ"
    assert category["id"] in {
        entry["id"] for entry in client.get("/api/menu/categories", headers=headers).json()
    }

    updated_category = client.patch(
        f"/api/menu/categories/{category['id']}",
        headers=headers,
        json={"description_en": "Updated description"},
    )
    assert updated_category.status_code == 200
    assert updated_category.json()["description_en"] == "Updated description"

    group_response = client.post(
        "/api/menu/modifier-groups",
        headers=headers,
        json={"name_lo": "ເພີ່ມເຄື່ອງ", "name_en": f"Extras {uuid.uuid4().hex[:8]}"},
    )
    assert group_response.status_code == 201
    group = group_response.json()
    group_update = client.patch(
        f"/api/menu/modifier-groups/{group['id']}",
        headers=headers,
        json={"max_selection": 2},
    )
    assert group_update.status_code == 200
    assert group_update.json()["max_selection"] == 2
    assert client.get(
        f"/api/menu/modifier-groups/{group['id']}", headers=headers
    ).json()["id"] == group["id"]
    option_response = client.post(
        f"/api/menu/modifier-groups/{group['id']}/options",
        headers=headers,
        json={"name_lo": "ເພີ່ມຊີດ", "name_en": "Extra cheese", "price_delta": "2500.50"},
    )
    assert option_response.status_code == 201
    assert option_response.json()["price_delta"] == "2500.50"
    option = client.patch(
        f"/api/menu/modifier-groups/{group['id']}/options/{option_response.json()['id']}",
        headers=headers,
        json={"price_delta": "2750.25"},
    )
    assert option.status_code == 200
    assert option.json()["price_delta"] == "2750.25"

    item_response = client.post(
        "/api/menu/items",
        headers=headers,
        json={
            "category_id": category["id"],
            "name_lo": "  ເຂົ້າຜັດ ",
            "name_en": "Fried rice",
            "description_lo": "ເຂົ້າຜັດໃໝ່",
            "price": "12500.25",
            "modifier_group_ids": [group["id"]],
        },
    )
    assert item_response.status_code == 201
    item = item_response.json()
    assert item["name_lo"] == "ເຂົ້າຜັດ"
    assert item["price"] == "12500.25"
    assert item["modifier_groups"][0]["id"] == group["id"]
    assert item["id"] in {
        entry["id"] for entry in client.get("/api/menu/items", headers=headers).json()
    }
    assert client.get(f"/api/menu/items/{item['id']}", headers=headers).json()["id"] == item["id"]
    item_update = client.patch(
        f"/api/menu/items/{item['id']}",
        headers=headers,
        json={"description_en": "Wok-fried rice"},
    )
    assert item_update.status_code == 200
    assert item_update.json()["description_en"] == "Wok-fried rice"

    assert client.delete(
        f"/api/menu/categories/{category['id']}", headers=headers
    ).status_code == 409

    branch = client.get("/api/menu/branches", headers=headers).json()[0]
    branch_response = client.put(
        f"/api/menu/items/{item['id']}/branches/{branch['id']}",
        headers=headers,
        json={"price_override": "13750.75", "is_available": False},
    )
    assert branch_response.status_code == 200
    assert branch_response.json()["effective_price"] == "13750.75"
    assert branch_response.json()["effective_available"] is False

    branch_items = client.get(
        f"/api/menu/items?branch_id={branch['id']}&category_id={category['id']}",
        headers=headers,
    )
    assert branch_items.status_code == 200
    assert branch_items.json()[0]["effective_price"] == "13750.75"
    assert branch_items.json()[0]["effective_available"] is False
    assert branch_items.json()[0]["price"] == "12500.25"

    global_items = client.get(
        f"/api/menu/items?category_id={category['id']}",
        headers=headers,
    )
    assert global_items.status_code == 200
    assert global_items.json()[0]["effective_price"] == "12500.25"
    assert global_items.json()[0]["effective_available"] is True
    assert client.delete(
        f"/api/menu/items/{item['id']}/branches/{branch['id']}",
        headers=headers,
    ).status_code == 204
    assert client.get(
        f"/api/menu/items/{item['id']}?branch_id={branch['id']}",
        headers=headers,
    ).json()["branch_overrides"] == []

    image = Image.new("RGB", (4, 4), color=(200, 80, 20))
    image_data = io.BytesIO()
    image.save(image_data, format="PNG")
    upload_response = client.post(
        f"/api/menu/items/{item['id']}/image",
        headers=headers,
        files={"image": ("menu.png", image_data.getvalue(), "image/png")},
    )
    assert upload_response.status_code == 200
    image_url = upload_response.json()["image_url"]
    assert image_url.startswith("/uploads/menu/")
    assert client.get(image_url).status_code == 200

    assert client.delete(f"/api/menu/items/{item['id']}", headers=headers).status_code == 204
    assert client.get(image_url).status_code == 404
    assert client.delete(f"/api/menu/categories/{category['id']}", headers=headers).status_code == 204
    assert client.delete(
        f"/api/menu/modifier-groups/{group['id']}/options/{option_response.json()['id']}",
        headers=headers,
    ).status_code == 204
    assert client.delete(f"/api/menu/modifier-groups/{group['id']}", headers=headers).status_code == 204

    with SessionLocal() as db:
        audit_entry = db.scalar(
            select(AuditLog).where(
                AuditLog.entity_type == "menu_item",
                AuditLog.entity_id == uuid.UUID(item["id"]),
                AuditLog.action == "menu.item.created",
            )
        )
    assert audit_entry is not None


def test_menu_api_validation_and_authentication():
    assert client.get("/api/menu/categories").status_code == 401
    headers = admin_headers()
    assert client.post(
        "/api/menu/categories",
        headers=headers,
        json={"name_lo": "   ", "name_en": "Blank"},
    ).status_code == 422
    assert client.post(
        "/api/menu/modifier-groups",
        headers=headers,
        json={"name_lo": "Size", "name_en": "Size", "min_selection": 3, "max_selection": 2},
    ).status_code == 422
    group_response = client.post(
        "/api/menu/modifier-groups",
        headers=headers,
        json={"name_lo": "Negative", "name_en": "Negative", "min_selection": 0, "max_selection": 1},
    )
    assert group_response.status_code == 201
    assert client.delete(
        f"/api/menu/modifier-groups/{group_response.json()['id']}",
        headers=headers,
    ).status_code == 204


def test_menu_branch_scope_hides_other_branch_overrides():
    headers = admin_headers()
    restaurant_id = client.get("/api/restaurants/current", headers=headers).json()["id"]
    branch_ids = []
    for label in ("Menu Scope A", "Menu Scope B"):
        response = client.post(
            "/api/branches",
            headers=headers,
            json={
                "restaurant_id": restaurant_id,
                "name": label,
                "code": f"M{uuid.uuid4().hex[:8]}",
            },
        )
        assert response.status_code == 201
        branch_ids.append(response.json()["id"])

    category = client.post(
        "/api/menu/categories",
        headers=headers,
        json={"name_lo": "ສາຂາ", "name_en": f"Scoped {uuid.uuid4().hex[:8]}"},
    ).json()
    item = client.post(
        "/api/menu/items",
        headers=headers,
        json={
            "category_id": category["id"],
            "name_lo": "ເມນູສາຂາ",
            "name_en": f"Branch menu {uuid.uuid4().hex[:8]}",
            "price": "9000",
        },
    ).json()
    assert client.put(
        f"/api/menu/items/{item['id']}/branches/{branch_ids[1]}",
        headers=headers,
        json={"price_override": "11000"},
    ).status_code == 200

    role = client.post(
        "/api/roles",
        headers=headers,
        json={
            "name": f"Menu Scope Role {uuid.uuid4().hex[:8]}",
            "permission_codes": ["menu.view", "menu.manage"],
        },
    )
    assert role.status_code == 201
    user = client.post(
        "/api/users",
        headers=headers,
        json={
            "restaurant_id": restaurant_id,
            "full_name": "Menu Scope User",
            "email": f"menu-scope-{uuid.uuid4().hex[:8]}@example.com",
            "password": "ScopedMenu123!",
            "role_ids": [role.json()["id"]],
            "branch_ids": [branch_ids[0]],
        },
    )
    assert user.status_code == 201
    login = client.post(
        "/api/auth/login",
        json={"email": user.json()["email"], "password": "ScopedMenu123!"},
    )
    assert login.status_code == 200
    scoped_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    access = client.get("/api/menu/context", headers=scoped_headers)
    assert access.status_code == 200
    assert access.json() == {
        "can_manage_menu": True,
        "can_manage_catalog": False,
        "branch_scoped": True,
    }
    visible_branches = client.get("/api/menu/branches", headers=scoped_headers)
    assert [branch["id"] for branch in visible_branches.json()] == [branch_ids[0]]
    visible_item = client.get(f"/api/menu/items/{item['id']}", headers=scoped_headers)
    assert visible_item.status_code == 200
    assert visible_item.json()["branch_overrides"] == []
    own_override = client.put(
        f"/api/menu/items/{item['id']}/branches/{branch_ids[0]}",
        headers=scoped_headers,
        json={"price_override": "9500"},
    )
    assert own_override.status_code == 200
    refreshed_item = client.get(f"/api/menu/items/{item['id']}", headers=scoped_headers)
    assert [entry["branch_id"] for entry in refreshed_item.json()["branch_overrides"]] == [branch_ids[0]]
    assert client.patch(
        f"/api/menu/items/{item['id']}",
        headers=scoped_headers,
        json={"price": "8000"},
    ).status_code == 403
    assert client.post(
        "/api/menu/categories",
        headers=scoped_headers,
        json={"name_lo": "ບໍ່ໄດ້", "name_en": "Denied"},
    ).status_code == 403
    assert client.get(
        f"/api/menu/items/{item['id']}?branch_id={branch_ids[1]}",
        headers=scoped_headers,
    ).status_code == 404
    assert client.put(
        f"/api/menu/items/{item['id']}/branches/{branch_ids[1]}",
        headers=scoped_headers,
        json={"is_available": False},
    ).status_code == 404
