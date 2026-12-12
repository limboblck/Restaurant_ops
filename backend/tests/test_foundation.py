from fastapi.testclient import TestClient
import uuid
import os
from dotenv import load_dotenv

load_dotenv()

from app.main import app

client = TestClient(app)
ADMIN_PASSWORD = os.environ["SEED_ADMIN_PASSWORD"]


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_login_and_authorized_endpoints():
    login = client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": ADMIN_PASSWORD},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "admin@example.com"

    branches = client.get("/api/branches", headers=headers)
    assert branches.status_code == 200
    assert len(branches.json()) >= 1

    users = client.get("/api/users", headers=headers)
    assert users.status_code == 200
    assert len(users.json()) >= 1

    roles = client.get("/api/roles", headers=headers)
    assert roles.status_code == 200
    assert len(roles.json()) >= 7


def test_invalid_login():
    response = client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "wrong-password"},
    )
    assert response.status_code == 401


def test_requires_authentication():
    assert client.get("/api/users").status_code == 401


def test_create_update_branch_and_role_user():
    login = client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": ADMIN_PASSWORD},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    restaurant = client.get("/api/restaurants/current", headers=headers)
    assert restaurant.status_code == 200
    restaurant_id = restaurant.json()["id"]

    code = f"T{uuid.uuid4().hex[:8]}"
    branch = client.post(
        "/api/branches",
        headers=headers,
        json={"restaurant_id": restaurant_id, "name": "Test Branch", "code": code},
    )
    assert branch.status_code == 201
    branch_id = branch.json()["id"]

    duplicate = client.post(
        "/api/branches",
        headers=headers,
        json={"restaurant_id": restaurant_id, "name": "Duplicate", "code": code},
    )
    assert duplicate.status_code == 409

    updated = client.patch(
        f"/api/branches/{branch_id}",
        headers=headers,
        json={"name": "Updated Test Branch", "is_active": True},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Updated Test Branch"

    role = client.post(
        "/api/roles",
        headers=headers,
        json={"name": f"Test Role {uuid.uuid4().hex[:8]}", "permission_codes": ["dashboard.view"]},
    )
    assert role.status_code == 201

    role_update_name = f"Updated Test Role {uuid.uuid4().hex[:8]}"
    role_update = client.patch(
        f"/api/roles/{role.json()['id']}",
        headers=headers,
        json={"name": role_update_name, "permission_codes": ["dashboard.view", "reports.view"]},
    )
    assert role_update.status_code == 200

    email = f"user-{uuid.uuid4().hex[:8]}@example.com"
    user = client.post(
        "/api/users",
        headers=headers,
        json={
            "restaurant_id": restaurant_id,
            "full_name": "Test User",
            "email": email,
            "password": "StrongPass123!",
            "role_ids": [role.json()["id"]],
            "branch_ids": [branch_id],
        },
    )
    assert user.status_code == 201

    user_update = client.patch(
        f"/api/users/{user.json()['id']}",
        headers=headers,
        json={"full_name": "Updated Test User", "branch_ids": [branch_id]},
    )
    assert user_update.status_code == 200
    assert user_update.json()["full_name"] == "Updated Test User"


def test_rejects_cross_branch_relationships():
    login = client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": ADMIN_PASSWORD},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    restaurant = client.get("/api/restaurants/current", headers=headers).json()

    foreign_restaurant = client.post(
        "/api/restaurants",
        headers=headers,
        json={"name": "Not Implemented"},
    )
    assert foreign_restaurant.status_code in (404, 405)

    invalid_branch = uuid.uuid4()
    response = client.post(
        "/api/users",
        headers=headers,
        json={
            "restaurant_id": restaurant["id"],
            "full_name": "Invalid Assignment",
            "email": f"invalid-{uuid.uuid4().hex}@example.com",
            "password": "StrongPass123!",
            "branch_ids": [str(invalid_branch)],
        },
    )
    assert response.status_code == 400


def test_role_permissions_and_branch_scoped_access():
    login = client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": ADMIN_PASSWORD},
    )
    admin_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    restaurant_id = client.get("/api/restaurants/current", headers=admin_headers).json()["id"]

    branches = []
    for label in ("Scope A", "Scope B"):
        response = client.post(
            "/api/branches",
            headers=admin_headers,
            json={
                "restaurant_id": restaurant_id,
                "name": label,
                "code": f"S{uuid.uuid4().hex[:8]}",
            },
        )
        assert response.status_code == 201
        branches.append(response.json())

    role = client.post(
        "/api/roles",
        headers=admin_headers,
        json={
            "name": f"Branch Operator {uuid.uuid4().hex[:8]}",
            "permission_codes": ["branches.view", "branches.manage", "users.manage"],
        },
    )
    assert role.status_code == 201

    scoped_user = client.post(
        "/api/users",
        headers=admin_headers,
        json={
            "restaurant_id": restaurant_id,
            "full_name": "Branch A Operator",
            "email": f"branch-a-{uuid.uuid4().hex[:8]}@example.com",
            "password": "ScopedPass123!",
            "role_ids": [role.json()["id"]],
            "branch_ids": [branches[0]["id"]],
        },
    )
    assert scoped_user.status_code == 201

    other_user = client.post(
        "/api/users",
        headers=admin_headers,
        json={
            "restaurant_id": restaurant_id,
            "full_name": "Branch B Operator",
            "email": f"branch-b-{uuid.uuid4().hex[:8]}@example.com",
            "password": "ScopedPass123!",
            "role_ids": [role.json()["id"]],
            "branch_ids": [branches[1]["id"]],
        },
    )
    assert other_user.status_code == 201

    scoped_login = client.post(
        "/api/auth/login",
        json={"email": scoped_user.json()["email"], "password": "ScopedPass123!"},
    )
    assert scoped_login.status_code == 200
    scoped_headers = {"Authorization": f"Bearer {scoped_login.json()['access_token']}"}

    visible_branches = client.get("/api/branches", headers=scoped_headers)
    assert [branch["id"] for branch in visible_branches.json()] == [branches[0]["id"]]
    assert client.get(f"/api/branches/{branches[1]['id']}", headers=scoped_headers).status_code == 404
    assert client.patch(
        f"/api/branches/{branches[1]['id']}",
        headers=scoped_headers,
        json={"name": "Unauthorized"},
    ).status_code == 404
    assert client.post(
        "/api/branches",
        headers=scoped_headers,
        json={"restaurant_id": restaurant_id, "name": "Unauthorized", "code": "UNAUTH"},
    ).status_code == 403

    visible_users = client.get("/api/users", headers=scoped_headers)
    assert visible_users.status_code == 200
    assert other_user.json()["id"] not in {user["id"] for user in visible_users.json()}
    assert client.get(f"/api/users/{other_user.json()['id']}", headers=scoped_headers).status_code == 404

    cross_branch_user = client.post(
        "/api/users",
        headers=scoped_headers,
        json={
            "restaurant_id": restaurant_id,
            "full_name": "Out of Scope",
            "email": f"out-of-scope-{uuid.uuid4().hex[:8]}@example.com",
            "password": "ScopedPass123!",
            "branch_ids": [branches[1]["id"]],
        },
    )
    assert cross_branch_user.status_code == 403

    super_admin_role = client.get("/api/roles", headers=admin_headers).json()
    super_admin_role_id = next(role["id"] for role in super_admin_role if role["name"] == "Super Admin")
    assert client.patch(
        f"/api/roles/{super_admin_role_id}",
        headers=admin_headers,
        json={"name": "Renamed System Role"},
    ).status_code == 403
    privilege_escalation = client.patch(
        f"/api/users/{scoped_user.json()['id']}",
        headers=scoped_headers,
        json={"role_ids": [super_admin_role_id]},
    )
    assert privilege_escalation.status_code == 403

    assert client.get("/api/roles", headers=scoped_headers).status_code == 403


def test_cors_preflight_for_vite_origin():
    response = client.options(
        "/api/auth/login",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
