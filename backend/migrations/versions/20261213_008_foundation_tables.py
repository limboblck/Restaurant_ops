"""add foundation tables for standalone modules

Revision ID: 20261213_008
Revises: 283e52fb664a
Create Date: 2026-12-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261213_008"
down_revision: Union[str, None] = "283e52fb664a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("phone", sa.String(50), nullable=False),
        sa.Column("email", sa.String(320)),
        sa.Column("tier", sa.String(30), nullable=False, server_default="general"),
        sa.Column("loyalty_points", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("birth_date", sa.Date()),
        sa.Column("notes", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("restaurant_id", "phone", name="uq_customers_restaurant_phone"),
    )
    op.create_index("ix_customers_restaurant_id", "customers", ["restaurant_id"])
    op.create_index("ix_customers_phone", "customers", ["phone"])

    op.create_table(
        "inventory_items",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sku", sa.String(50), nullable=False),
        sa.Column("name_lo", sa.String(200), nullable=False),
        sa.Column("name_en", sa.String(200)),
        sa.Column("category", sa.String(100), nullable=False, server_default="ທົ່ວໄປ"),
        sa.Column("unit", sa.String(30), nullable=False, server_default="ກິໂລ"),
        sa.Column("current_stock", sa.Numeric(12, 3), nullable=False, server_default="0"),
        sa.Column("reorder_level", sa.Numeric(12, 3), nullable=False, server_default="5"),
        sa.Column("unit_cost", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("notes", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("branch_id", "sku", name="uq_inventory_branch_sku"),
        sa.CheckConstraint("current_stock >= 0", name="ck_inventory_stock_nonnegative"),
        sa.CheckConstraint("reorder_level >= 0", name="ck_inventory_reorder_nonnegative"),
        sa.CheckConstraint("unit_cost >= 0", name="ck_inventory_cost_nonnegative"),
    )
    op.create_index("ix_inventory_items_restaurant_id", "inventory_items", ["restaurant_id"])
    op.create_index("ix_inventory_items_branch_id", "inventory_items", ["branch_id"])
    op.create_index("ix_inventory_items_branch_active", "inventory_items", ["branch_id", "is_active"])

    op.create_table(
        "inventory_movements",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("inventory_items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("movement_type", sa.String(20), nullable=False),
        sa.Column("quantity_delta", sa.Numeric(12, 3), nullable=False),
        sa.Column("balance_before", sa.Numeric(12, 3), nullable=False),
        sa.Column("balance_after", sa.Numeric(12, 3), nullable=False),
        sa.Column("unit_cost", sa.Numeric(12, 2)),
        sa.Column("reason", sa.String(300)),
        sa.Column("created_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("movement_type IN ('stock_in', 'stock_out', 'waste', 'adjustment')", name="ck_inventory_movement_type"),
    )
    op.create_index("ix_inventory_movements_branch_id", "inventory_movements", ["branch_id"])
    op.create_index("ix_inventory_movements_item_created", "inventory_movements", ["item_id", "created_at"])

    op.create_table(
        "suppliers",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("contact_person", sa.String(200)),
        sa.Column("phone", sa.String(50)),
        sa.Column("email", sa.String(320)),
        sa.Column("address", sa.Text()),
        sa.Column("notes", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("restaurant_id", "name", name="uq_suppliers_restaurant_name"),
    )
    op.create_index("ix_suppliers_restaurant_id", "suppliers", ["restaurant_id"])

    op.create_table(
        "purchase_orders",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(as_uuid=True), sa.ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("po_number", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="ordered"),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("notes", sa.Text()),
        sa.Column("ordered_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("received_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("received_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("branch_id", "po_number", name="uq_po_branch_number"),
        sa.CheckConstraint("status IN ('ordered', 'received', 'cancelled')", name="ck_po_status"),
        sa.CheckConstraint("total_amount >= 0", name="ck_po_total_nonnegative"),
    )
    op.create_index("ix_purchase_orders_restaurant_id", "purchase_orders", ["restaurant_id"])
    op.create_index("ix_purchase_orders_branch_id", "purchase_orders", ["branch_id"])
    op.create_index("ix_purchase_orders_supplier_id", "purchase_orders", ["supplier_id"])
    op.create_index("ix_po_branch_status_created", "purchase_orders", ["branch_id", "status", "created_at"])

    op.create_table(
        "purchase_order_items",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("purchase_order_id", sa.Uuid(as_uuid=True), sa.ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("inventory_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("sku_snapshot", sa.String(50), nullable=False),
        sa.Column("name_lo_snapshot", sa.String(200), nullable=False),
        sa.Column("unit_snapshot", sa.String(30), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("unit_cost", sa.Numeric(12, 2), nullable=False),
        sa.Column("line_total", sa.Numeric(12, 2), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_po_item_qty_positive"),
        sa.CheckConstraint("unit_cost >= 0", name="ck_po_item_cost_nonnegative"),
    )
    op.create_index("ix_purchase_order_items_purchase_order_id", "purchase_order_items", ["purchase_order_id"])

    op.create_table(
        "restaurant_settings",
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("name_lo", sa.String(200), nullable=False),
        sa.Column("name_en", sa.String(200)),
        sa.Column("phone", sa.String(50)),
        sa.Column("email", sa.String(320)),
        sa.Column("address", sa.Text()),
        sa.Column("tax_id", sa.String(100)),
        sa.Column("currency_code", sa.String(10), nullable=False, server_default="LAK"),
        sa.Column("default_tax_rate", sa.Numeric(5, 2), nullable=False, server_default="0"),
        sa.Column("default_service_charge", sa.Numeric(5, 2), nullable=False, server_default="0"),
        sa.Column("receipt_footer_lo", sa.Text()),
        sa.Column("receipt_footer_en", sa.Text()),
        sa.Column("auto_print_receipt", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    op.create_table(
        "table_qr_tokens",
        sa.Column("table_id", sa.Uuid(as_uuid=True), sa.ForeignKey("dining_tables.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("token", sa.String(64), nullable=False, unique=True),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_table_qr_tokens_token", "table_qr_tokens", ["token"])


def downgrade() -> None:
    op.drop_table("table_qr_tokens")
    op.drop_table("restaurant_settings")
    op.drop_table("purchase_order_items")
    op.drop_table("purchase_orders")
    op.drop_table("suppliers")
    op.drop_table("inventory_movements")
    op.drop_table("inventory_items")
    op.drop_table("customers")
