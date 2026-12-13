"""add POS split bills, printer routes, and payment intent fields

Revision ID: 20261213_010
Revises: 20261213_009
Create Date: 2026-12-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261213_010"
down_revision: Union[str, None] = "20261213_009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("payment_attempts", sa.Column("payment_method", sa.String(length=30), nullable=True))
    op.add_column("payment_attempts", sa.Column("amount_due", sa.Numeric(12, 2), nullable=True))
    op.add_column("payment_attempts", sa.Column("amount_received", sa.Numeric(12, 2), nullable=True))
    op.add_column("payment_attempts", sa.Column("reference_no", sa.String(length=100), nullable=True))

    op.create_table(
        "order_bills",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("order_id", sa.Uuid(as_uuid=True), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("bill_number", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("subtotal", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("total", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("created_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("order_id", "bill_number", name="uq_order_bills_order_number"),
        sa.CheckConstraint("status IN ('open', 'paid', 'cancelled')", name="ck_order_bills_status"),
        sa.CheckConstraint("subtotal >= 0 AND total >= 0", name="ck_order_bills_amounts"),
    )
    op.create_index("ix_order_bills_restaurant_id", "order_bills", ["restaurant_id"])
    op.create_index("ix_order_bills_branch_id", "order_bills", ["branch_id"])
    op.create_index("ix_order_bills_order_id", "order_bills", ["order_id"])
    op.create_index("ix_order_bills_order_status", "order_bills", ["order_id", "status"])

    op.create_table(
        "order_bill_items",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("bill_id", sa.Uuid(as_uuid=True), sa.ForeignKey("order_bills.id", ondelete="CASCADE"), nullable=False),
        sa.Column("order_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("order_items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.UniqueConstraint("bill_id", "order_item_id", name="uq_order_bill_items_bill_item"),
        sa.CheckConstraint("quantity >= 0", name="ck_order_bill_items_quantity"),
        sa.CheckConstraint("amount >= 0", name="ck_order_bill_items_amount"),
    )
    op.create_index("ix_order_bill_items_bill", "order_bill_items", ["bill_id"])

    op.create_table(
        "printer_routes",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("route_type", sa.String(20), nullable=False, server_default="receipt"),
        sa.Column("transport", sa.String(20), nullable=False, server_default="browser"),
        sa.Column("endpoint", sa.String(500)),
        sa.Column("paper_width_mm", sa.Integer(), nullable=False, server_default="80"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("settings", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("created_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("branch_id", "name", name="uq_printer_routes_branch_name"),
        sa.CheckConstraint("route_type IN ('receipt', 'kitchen')", name="ck_printer_routes_type"),
        sa.CheckConstraint("transport IN ('browser', 'network', 'usb', 'disabled')", name="ck_printer_routes_transport"),
    )
    op.create_index("ix_printer_routes_restaurant_id", "printer_routes", ["restaurant_id"])
    op.create_index("ix_printer_routes_branch_id", "printer_routes", ["branch_id"])
    op.create_index("ix_printer_routes_branch_active", "printer_routes", ["branch_id", "is_active"])

    op.create_table(
        "printer_jobs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("route_id", sa.Uuid(as_uuid=True), sa.ForeignKey("printer_routes.id", ondelete="SET NULL")),
        sa.Column("route_type", sa.String(20), nullable=False),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("operation_key", sa.String(150), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("error_detail", sa.String(500)),
        sa.Column("created_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('queued', 'printed', 'failed', 'cancelled')", name="ck_printer_jobs_status"),
    )
    op.create_index("ix_printer_jobs_restaurant_id", "printer_jobs", ["restaurant_id"])
    op.create_index("ix_printer_jobs_branch_id", "printer_jobs", ["branch_id"])
    op.create_index("ix_printer_jobs_route_status", "printer_jobs", ["route_id", "status"])
    op.create_index("ix_printer_jobs_created_at", "printer_jobs", ["created_at"])


def downgrade() -> None:
    op.drop_table("printer_jobs")
    op.drop_table("printer_routes")
    op.drop_table("order_bill_items")
    op.drop_table("order_bills")
    op.drop_column("payment_attempts", "reference_no")
    op.drop_column("payment_attempts", "amount_received")
    op.drop_column("payment_attempts", "amount_due")
    op.drop_column("payment_attempts", "payment_method")
