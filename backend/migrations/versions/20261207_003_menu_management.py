"""menu management

Revision ID: 20261207_003
Revises: 20261206_002
Create Date: 2026-12-07
"""
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa

revision: str = "20261207_003"
down_revision: Union[str, None] = "20261206_002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "menu_categories",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name_lo", sa.String(200), nullable=False),
        sa.Column("name_en", sa.String(200), nullable=False),
        sa.Column("description_lo", sa.Text()),
        sa.Column("description_en", sa.Text()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_menu_categories_restaurant_id", "menu_categories", ["restaurant_id"])

    op.create_table(
        "menu_items",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category_id", sa.Uuid(as_uuid=True), sa.ForeignKey("menu_categories.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name_lo", sa.String(200), nullable=False),
        sa.Column("name_en", sa.String(200), nullable=False),
        sa.Column("description_lo", sa.Text()),
        sa.Column("description_en", sa.Text()),
        sa.Column("image_url", sa.String(1000)),
        sa.Column("price", sa.Numeric(12, 2), nullable=False),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("price >= 0", name="ck_menu_item_price_nonnegative"),
    )
    op.create_index("ix_menu_items_restaurant_id", "menu_items", ["restaurant_id"])
    op.create_index("ix_menu_items_category_id", "menu_items", ["category_id"])

    op.create_table(
        "menu_item_branches",
        sa.Column("menu_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("menu_items.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("price_override", sa.Numeric(12, 2)),
        sa.Column("is_available", sa.Boolean()),
        sa.CheckConstraint(
            "price_override IS NULL OR price_override >= 0",
            name="ck_menu_item_branch_price_nonnegative",
        ),
    )

    op.create_table(
        "menu_modifier_groups",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name_lo", sa.String(200), nullable=False),
        sa.Column("name_en", sa.String(200), nullable=False),
        sa.Column("min_selection", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_selection", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("min_selection >= 0", name="ck_menu_modifier_group_min_nonnegative"),
        sa.CheckConstraint("max_selection >= 1", name="ck_menu_modifier_group_max_positive"),
        sa.CheckConstraint(
            "min_selection <= max_selection",
            name="ck_menu_modifier_group_selection_bounds",
        ),
    )
    op.create_index("ix_menu_modifier_groups_restaurant_id", "menu_modifier_groups", ["restaurant_id"])

    op.create_table(
        "menu_modifier_options",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("group_id", sa.Uuid(as_uuid=True), sa.ForeignKey("menu_modifier_groups.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name_lo", sa.String(200), nullable=False),
        sa.Column("name_en", sa.String(200), nullable=False),
        sa.Column("price_delta", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("price_delta >= 0", name="ck_menu_modifier_option_price_nonnegative"),
    )
    op.create_index("ix_menu_modifier_options_group_id", "menu_modifier_options", ["group_id"])

    op.create_table(
        "menu_item_modifier_groups",
        sa.Column("menu_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("menu_items.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("group_id", sa.Uuid(as_uuid=True), sa.ForeignKey("menu_modifier_groups.id", ondelete="CASCADE"), primary_key=True),
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("entity_type", sa.String(100), nullable=False),
        sa.Column("entity_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_audit_logs_restaurant_id", "audit_logs", ["restaurant_id"])
    op.create_index("ix_audit_logs_actor_id", "audit_logs", ["actor_id"])

    connection = op.get_bind()
    permission_table = sa.table(
        "permissions",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
    )
    role_table = sa.table(
        "roles",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("name", sa.String()),
    )
    role_permission_table = sa.table(
        "role_permissions",
        sa.column("role_id", sa.Uuid(as_uuid=True)),
        sa.column("permission_id", sa.Uuid(as_uuid=True)),
    )
    for code, name in (("menu.view", "View menu"), ("menu.manage", "Manage menu")):
        permission_id = connection.scalar(
            sa.select(permission_table.c.id).where(permission_table.c.code == code)
        )
        if permission_id is None:
            permission_id = uuid.uuid4()
            connection.execute(permission_table.insert().values(id=permission_id, code=code, name=name))
        admin_role_ids = connection.scalars(
            sa.select(role_table.c.id).where(role_table.c.name == "Super Admin")
        ).all()
        for role_id in admin_role_ids:
            already_linked = connection.scalar(
                sa.select(role_permission_table.c.role_id).where(
                    role_permission_table.c.role_id == role_id,
                    role_permission_table.c.permission_id == permission_id,
                )
            )
            if already_linked is None:
                connection.execute(
                    role_permission_table.insert().values(role_id=role_id, permission_id=permission_id)
                )


def downgrade() -> None:
    connection = op.get_bind()
    permission_table = sa.table(
        "permissions",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("code", sa.String()),
    )
    role_permission_table = sa.table(
        "role_permissions",
        sa.column("permission_id", sa.Uuid(as_uuid=True)),
    )
    permission_ids = connection.scalars(
        sa.select(permission_table.c.id).where(
            permission_table.c.code.in_(("menu.view", "menu.manage"))
        )
    ).all()
    if permission_ids:
        connection.execute(
            role_permission_table.delete().where(
                role_permission_table.c.permission_id.in_(permission_ids)
            )
        )
        connection.execute(permission_table.delete().where(permission_table.c.id.in_(permission_ids)))
    op.drop_table("audit_logs")
    op.drop_table("menu_item_modifier_groups")
    op.drop_index("ix_menu_modifier_options_group_id", table_name="menu_modifier_options")
    op.drop_table("menu_modifier_options")
    op.drop_index("ix_menu_modifier_groups_restaurant_id", table_name="menu_modifier_groups")
    op.drop_table("menu_modifier_groups")
    op.drop_table("menu_item_branches")
    op.drop_index("ix_menu_items_category_id", table_name="menu_items")
    op.drop_index("ix_menu_items_restaurant_id", table_name="menu_items")
    op.drop_table("menu_items")
    op.drop_index("ix_menu_categories_restaurant_id", table_name="menu_categories")
    op.drop_table("menu_categories")
