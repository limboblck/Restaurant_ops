"""add stock transfers, reservations, and inventory barcode support

Revision ID: 20261213_011
Revises: 20261213_010
Create Date: 2026-12-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261213_011"
down_revision: Union[str, None] = "20261213_010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("inventory_items", sa.Column("barcode", sa.String(length=100), nullable=True))
    op.create_unique_constraint(
        "uq_inventory_branch_barcode", "inventory_items", ["branch_id", "barcode"]
    )
    op.drop_constraint("ck_inventory_movement_type", "inventory_movements", type_="check")
    op.create_check_constraint(
        "ck_inventory_movement_type",
        "inventory_movements",
        "movement_type IN ('stock_in', 'stock_out', 'waste', 'adjustment', 'stock_transfer_in', 'stock_transfer_out')",
    )

    op.create_table(
        "stock_reservations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("order_id", sa.Uuid(as_uuid=True), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("order_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("order_items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("ingredient_id", sa.Uuid(as_uuid=True), sa.ForeignKey("ingredients.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("inventory_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("inventory_items.id", ondelete="SET NULL")),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="reserved"),
        sa.Column("reserved_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("order_item_id", "ingredient_id", name="uq_stock_reservations_order_item_ingredient"),
        sa.CheckConstraint("quantity > 0", name="ck_stock_reservations_quantity_positive"),
        sa.CheckConstraint("status IN ('reserved', 'released', 'consumed')", name="ck_stock_reservations_status"),
    )
    op.create_index("ix_stock_reservations_restaurant_id", "stock_reservations", ["restaurant_id"])
    op.create_index("ix_stock_reservations_branch_id", "stock_reservations", ["branch_id"])
    op.create_index("ix_stock_reservations_branch_status", "stock_reservations", ["branch_id", "status"])
    op.create_index("ix_stock_reservations_order_id", "stock_reservations", ["order_id"])
    op.create_index("ix_stock_reservations_order_status", "stock_reservations", ["order_id", "status"])
    op.create_index("ix_stock_reservations_order_item_id", "stock_reservations", ["order_item_id"])
    op.create_index("ix_stock_reservations_ingredient_id", "stock_reservations", ["ingredient_id"])
    op.create_index("ix_stock_reservations_inventory_item_id", "stock_reservations", ["inventory_item_id"])

    op.create_table(
        "stock_transfers",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("destination_branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("note", sa.String(500)),
        sa.Column("created_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("dispatched_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("received_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("dispatched_at", sa.DateTime(timezone=True)),
        sa.Column("received_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("source_branch_id <> destination_branch_id", name="ck_stock_transfers_distinct_branches"),
        sa.CheckConstraint("status IN ('draft', 'in_transit', 'received', 'cancelled')", name="ck_stock_transfers_status"),
    )
    op.create_index("ix_stock_transfers_restaurant_id", "stock_transfers", ["restaurant_id"])
    op.create_index("ix_stock_transfers_source_branch_id", "stock_transfers", ["source_branch_id"])
    op.create_index("ix_stock_transfers_destination_branch_id", "stock_transfers", ["destination_branch_id"])
    op.create_index("ix_stock_transfers_restaurant_created", "stock_transfers", ["restaurant_id", "created_at"])
    op.create_index("ix_stock_transfers_source_status", "stock_transfers", ["source_branch_id", "status"])
    op.create_index("ix_stock_transfers_destination_status", "stock_transfers", ["destination_branch_id", "status"])

    op.create_table(
        "stock_transfer_items",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("transfer_id", sa.Uuid(as_uuid=True), sa.ForeignKey("stock_transfers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_inventory_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("destination_inventory_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("sku_snapshot", sa.String(50), nullable=False),
        sa.Column("name_lo_snapshot", sa.String(200), nullable=False),
        sa.Column("unit_snapshot", sa.String(30), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("unit_cost", sa.Numeric(12, 2), nullable=False),
        sa.UniqueConstraint("transfer_id", "source_inventory_item_id", name="uq_stock_transfer_items_transfer_source"),
        sa.CheckConstraint("quantity > 0", name="ck_stock_transfer_items_quantity_positive"),
    )
    op.create_index("ix_stock_transfer_items_transfer_id", "stock_transfer_items", ["transfer_id"])


def downgrade() -> None:
    op.drop_table("stock_transfer_items")
    op.drop_table("stock_transfers")
    op.drop_table("stock_reservations")
    op.drop_constraint("ck_inventory_movement_type", "inventory_movements", type_="check")
    op.create_check_constraint(
        "ck_inventory_movement_type",
        "inventory_movements",
        "movement_type IN ('stock_in', 'stock_out', 'waste', 'adjustment')",
    )
    op.drop_constraint("uq_inventory_branch_barcode", "inventory_items", type_="unique")
    op.drop_column("inventory_items", "barcode")
