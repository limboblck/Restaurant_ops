"""POS orders and kitchen submission preparation

Revision ID: 20261207_005
Revises: 20261207_004
Create Date: 2026-12-07
"""
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa

revision: str = "20261207_005"
down_revision: Union[str, None] = "20261207_004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "branches",
        sa.Column("order_sequence", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "branches",
        sa.Column("tax_rate", sa.Numeric(5, 2), nullable=False, server_default="0"),
    )
    op.add_column(
        "branches",
        sa.Column("service_charge_rate", sa.Numeric(5, 2), nullable=False, server_default="0"),
    )

    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("table_session_id", sa.Uuid(as_uuid=True), sa.ForeignKey("dining_table_sessions.id", ondelete="RESTRICT")),
        sa.Column("order_number", sa.String(30), nullable=False),
        sa.Column("order_type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="draft"),
        sa.Column("payment_status", sa.String(20), nullable=False, server_default="unpaid"),
        sa.Column("is_held", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("currency", sa.String(3), nullable=False, server_default="LAK"),
        sa.Column("customer_name", sa.String(200)),
        sa.Column("customer_phone", sa.String(50)),
        sa.Column("pickup_notes", sa.Text()),
        sa.Column("delivery_address", sa.Text()),
        sa.Column("delivery_instructions", sa.Text()),
        sa.Column("subtotal", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("item_discount_total", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("order_discount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("service_charge_rate", sa.Numeric(5, 2), nullable=False, server_default="0"),
        sa.Column("service_charge", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("tax_rate", sa.Numeric(5, 2), nullable=False, server_default="0"),
        sa.Column("tax_amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("delivery_fee", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("grand_total", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("idempotency_key", sa.String(100)),
        sa.Column("request_hash", sa.String(64)),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("updated_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("branch_id", "order_number", name="uq_orders_branch_order_number"),
        sa.UniqueConstraint("branch_id", "idempotency_key", name="uq_orders_branch_idempotency"),
        sa.CheckConstraint("order_type IN ('dine_in', 'takeaway', 'delivery')", name="ck_orders_order_type"),
        sa.CheckConstraint(
            "status IN ('draft', 'confirmed', 'sent_to_kitchen', 'preparing', 'ready', 'served', 'completed', 'cancelled')",
            name="ck_orders_status",
        ),
        sa.CheckConstraint(
            "payment_status IN ('unpaid', 'partially_paid', 'paid', 'refunded')",
            name="ck_orders_payment_status",
        ),
        sa.CheckConstraint(
            "subtotal >= 0 AND item_discount_total >= 0 AND order_discount >= 0 "
            "AND service_charge >= 0 AND tax_amount >= 0 AND delivery_fee >= 0 AND grand_total >= 0",
            name="ck_orders_amounts_nonnegative",
        ),
        sa.CheckConstraint(
            "tax_rate BETWEEN 0 AND 100 AND service_charge_rate BETWEEN 0 AND 100",
            name="ck_orders_rates_bounds",
        ),
    )
    op.create_index("ix_orders_branch_status_created", "orders", ["branch_id", "status", "created_at"])
    op.create_index("ix_orders_table_session", "orders", ["table_session_id"])

    op.create_table(
        "order_items",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("order_id", sa.Uuid(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("menu_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("menu_items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("replaces_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("order_items.id", ondelete="RESTRICT")),
        sa.Column("name_lo_snapshot", sa.String(200), nullable=False),
        sa.Column("name_en_snapshot", sa.String(200), nullable=False),
        sa.Column("image_url_snapshot", sa.String(1000)),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("line_subtotal", sa.Numeric(12, 2), nullable=False),
        sa.Column("item_discount_amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("superseded_by_id", sa.Uuid(as_uuid=True), sa.ForeignKey("order_items.id", ondelete="RESTRICT")),
        sa.Column("kitchen_submitted_at", sa.DateTime(timezone=True)),
        sa.Column("kitchen_voided_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("quantity BETWEEN 1 AND 999", name="ck_order_item_quantity"),
        sa.CheckConstraint(
            "unit_price >= 0 AND line_subtotal >= 0 AND item_discount_amount >= 0",
            name="ck_order_item_amounts_nonnegative",
        ),
    )
    op.create_index("ix_order_items_order_active", "order_items", ["order_id", "is_active"])

    op.create_table(
        "order_item_modifiers",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("order_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("order_items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("modifier_option_id", sa.Uuid(as_uuid=True), sa.ForeignKey("menu_modifier_options.id", ondelete="SET NULL")),
        sa.Column("group_name_lo_snapshot", sa.String(200), nullable=False),
        sa.Column("group_name_en_snapshot", sa.String(200), nullable=False),
        sa.Column("name_lo_snapshot", sa.String(200), nullable=False),
        sa.Column("name_en_snapshot", sa.String(200), nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint("unit_price >= 0 AND quantity BETWEEN 1 AND 20", name="ck_order_item_modifier_amount_quantity"),
    )
    op.create_index("ix_order_item_modifiers_order_item_id", "order_item_modifiers", ["order_item_id"])

    op.create_table(
        "order_status_history",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("order_id", sa.Uuid(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("from_status", sa.String(30)),
        sa.Column("to_status", sa.String(30), nullable=False),
        sa.Column("reason", sa.String(500)),
        sa.Column("changed_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_order_status_history_order_id", "order_status_history", ["order_id"])

    op.create_table(
        "order_cancellations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("order_id", sa.Uuid(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), unique=True, nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("cancelled_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "order_adjustments",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("order_id", sa.Uuid(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("order_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("order_items.id", ondelete="RESTRICT")),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("rate", sa.Numeric(5, 2)),
        sa.Column("description", sa.String(200), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("amount >= 0", name="ck_order_adjustment_amount_nonnegative"),
    )
    op.create_index("ix_order_adjustments_order_revision", "order_adjustments", ["order_id", "revision_number"])

    op.create_table(
        "order_edit_history",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("order_id", sa.Uuid(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(500)),
        sa.Column("before_snapshot", sa.JSON(), nullable=False),
        sa.Column("after_snapshot", sa.JSON(), nullable=False),
        sa.Column("changed_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_order_edit_history_order_id", "order_edit_history", ["order_id"])

    op.create_table(
        "kitchen_stations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name_lo", sa.String(100), nullable=False),
        sa.Column("name_en", sa.String(100), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("id", "branch_id", name="uq_kitchen_station_id_branch"),
        sa.UniqueConstraint("branch_id", "name_en", name="uq_kitchen_station_branch_name"),
    )
    op.create_index("ix_kitchen_stations_branch_id", "kitchen_stations", ["branch_id"])

    op.create_table(
        "menu_item_kitchen_stations",
        sa.Column("menu_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("menu_items.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("station_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["station_id", "branch_id"],
            ["kitchen_stations.id", "kitchen_stations.branch_id"],
            name="fk_menu_item_kitchen_station_station_branch",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "kitchen_tickets",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("order_id", sa.Uuid(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("station_id", sa.Uuid(as_uuid=True), sa.ForeignKey("kitchen_stations.id", ondelete="RESTRICT")),
        sa.Column("submission_number", sa.Integer(), nullable=False),
        sa.Column("submitted_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "order_id",
            "station_id",
            "submission_number",
            name="uq_kitchen_ticket_order_station_submission",
        ),
    )
    op.create_index("ix_kitchen_tickets_order_created", "kitchen_tickets", ["order_id", "created_at"])

    op.create_table(
        "kitchen_ticket_items",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("ticket_id", sa.Uuid(as_uuid=True), sa.ForeignKey("kitchen_tickets.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("order_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("order_items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("name_lo_snapshot", sa.String(200), nullable=False),
        sa.Column("name_en_snapshot", sa.String(200), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("ticket_id", "order_item_id", name="uq_kitchen_ticket_item_action"),
    )

    connection = op.get_bind()
    permission_table = sa.table(
        "permissions",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
    )
    role_table = sa.table("roles", sa.column("id", sa.Uuid(as_uuid=True)), sa.column("name", sa.String()))
    role_permission_table = sa.table(
        "role_permissions",
        sa.column("role_id", sa.Uuid(as_uuid=True)),
        sa.column("permission_id", sa.Uuid(as_uuid=True)),
    )
    code = "orders.view"
    permission_id = connection.scalar(
        sa.select(permission_table.c.id).where(permission_table.c.code == code)
    )
    if permission_id is None:
        permission_id = uuid.uuid4()
        connection.execute(
            permission_table.insert().values(id=permission_id, code=code, name="View orders")
        )
    admin_role_ids = connection.scalars(
        sa.select(role_table.c.id).where(role_table.c.name == "Super Admin")
    ).all()
    for role_id in admin_role_ids:
        existing = connection.scalar(
            sa.select(role_permission_table.c.role_id).where(
                role_permission_table.c.role_id == role_id,
                role_permission_table.c.permission_id == permission_id,
            )
        )
        if existing is None:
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
        sa.select(permission_table.c.id).where(permission_table.c.code == "orders.view")
    ).all()
    if permission_ids:
        connection.execute(
            role_permission_table.delete().where(
                role_permission_table.c.permission_id.in_(permission_ids)
            )
        )
        connection.execute(permission_table.delete().where(permission_table.c.id.in_(permission_ids)))
    op.drop_table("kitchen_ticket_items")
    op.drop_index("ix_kitchen_tickets_order_created", table_name="kitchen_tickets")
    op.drop_table("kitchen_tickets")
    op.drop_table("menu_item_kitchen_stations")
    op.drop_index("ix_kitchen_stations_branch_id", table_name="kitchen_stations")
    op.drop_table("kitchen_stations")
    op.drop_index("ix_order_edit_history_order_id", table_name="order_edit_history")
    op.drop_table("order_edit_history")
    op.drop_index("ix_order_adjustments_order_revision", table_name="order_adjustments")
    op.drop_table("order_adjustments")
    op.drop_table("order_cancellations")
    op.drop_index("ix_order_status_history_order_id", table_name="order_status_history")
    op.drop_table("order_status_history")
    op.drop_index("ix_order_item_modifiers_order_item_id", table_name="order_item_modifiers")
    op.drop_table("order_item_modifiers")
    op.drop_index("ix_order_items_order_active", table_name="order_items")
    op.drop_table("order_items")
    op.drop_index("ix_orders_table_session", table_name="orders")
    op.drop_index("ix_orders_branch_status_created", table_name="orders")
    op.drop_table("orders")
    op.drop_column("branches", "service_charge_rate")
    op.drop_column("branches", "tax_rate")
    op.drop_column("branches", "order_sequence")
