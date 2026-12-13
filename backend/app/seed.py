from sqlalchemy import select
from sqlalchemy.orm import Session
from dotenv import load_dotenv
import os

from app.database import SessionLocal
from app.models import Branch, Permission, Restaurant, Role, RolePermission, User, UserBranch, UserRole
from app.security import hash_password


SYSTEM_PERMISSIONS = [
    ("dashboard.view", "View dashboard"),
    ("branches.manage", "Manage branches"),
    ("branches.view", "View branches"),
    ("users.manage", "Manage users"),
    ("roles.manage", "Manage roles"),
    ("orders.manage", "Manage orders"),
    ("orders.view", "View orders"),
    ("payments.manage", "Manage payments"),
    ("kitchen.manage", "Manage kitchen"),
    ("settings.manage", "Manage restaurant settings"),
    ("inventory.manage", "Manage inventory"),
    ("inventory.view", "View inventory"),
    ("reports.view", "View reports"),
    ("menu.view", "View menu"),
    ("menu.manage", "Manage menu"),
    ("tables.view", "View dining tables"),
    ("tables.manage", "Manage dining tables"),
    ("kitchen.view", "View kitchen display"),
]

SYSTEM_ROLES = ["Super Admin", "Restaurant Owner", "Branch Manager", "Cashier", "Waiter", "Kitchen Staff", "Inventory Staff"]


def seed() -> None:
    load_dotenv()
    seed_password = os.getenv("SEED_ADMIN_PASSWORD")
    if not seed_password:
        raise RuntimeError("SEED_ADMIN_PASSWORD must be set before seeding")
    db: Session = SessionLocal()
    try:
        restaurant = db.scalar(select(Restaurant).limit(1))
        if restaurant is None:
            restaurant = Restaurant(name="Lao Restaurant POS", name_lo="ລະບົບ POS ຮ້ານອາຫານ")
            db.add(restaurant)
            db.flush()

        branch = db.scalar(select(Branch).where(Branch.restaurant_id == restaurant.id).limit(1))
        if branch is None:
            branch = Branch(restaurant_id=restaurant.id, name="Main Branch", code="MAIN", address="Vientiane")
            db.add(branch)
            db.flush()

        permissions = {}
        for code, name in SYSTEM_PERMISSIONS:
            permission = db.scalar(select(Permission).where(Permission.code == code))
            if permission is None:
                permission = Permission(code=code, name=name)
                db.add(permission)
                db.flush()
            permissions[code] = permission

        roles = {}
        for role_name in SYSTEM_ROLES:
            role = db.scalar(select(Role).where(Role.name == role_name))
            if role is None:
                role = Role(name=role_name, is_system=True)
                db.add(role)
                db.flush()
            roles[role_name] = role

        admin_role = roles["Super Admin"]
        existing_links = {
            rp.permission_id
            for rp in db.scalars(select(RolePermission).where(RolePermission.role_id == admin_role.id))
        }
        for permission in permissions.values():
            if permission.id not in existing_links:
                db.add(RolePermission(role_id=admin_role.id, permission_id=permission.id))

        kitchen_staff_role = roles["Kitchen Staff"]
        kitchen_permission = permissions["kitchen.view"]
        kitchen_staff_link = db.scalar(
            select(RolePermission).where(
                RolePermission.role_id == kitchen_staff_role.id,
                RolePermission.permission_id == kitchen_permission.id,
            )
        )
        if kitchen_staff_link is None:
            db.add(
                RolePermission(
                    role_id=kitchen_staff_role.id,
                    permission_id=kitchen_permission.id,
                )
            )

        admin = db.scalar(select(User).where(User.email == "admin@example.com"))
        if admin is None:
            admin = User(
                restaurant_id=restaurant.id,
                full_name="System Administrator",
                email="admin@example.com",
                password_hash=hash_password(seed_password),
            )
            db.add(admin)
            db.flush()
        existing_role = db.scalar(
            select(UserRole).where(UserRole.user_id == admin.id, UserRole.role_id == admin_role.id)
        )
        if existing_role is None:
            db.add(UserRole(user_id=admin.id, role_id=admin_role.id))

        db.query(UserBranch).filter(UserBranch.user_id == admin.id).delete()

        db.commit()
        print("Seed complete")
        print("Admin email: admin@example.com")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
