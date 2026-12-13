"""add core data for recipes, cash, payments, refunds, and delivery

Revision ID: 20261213_009
Revises: 20261213_008
Create Date: 2026-12-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261213_009"
down_revision: Union[str, None] = "20261213_008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_orders_payment_status", "orders", type_="check")
    op.create_check_constraint(
        "ck_orders_payment_status",
        "orders",
        "payment_status IN ('unpaid', 'partially_paid', 'paid', 'refunded', 'partially_refunded')",
    )

    op.add_column(
        "inventory_movements",
        sa.Column("dedupe_key", sa.String(length=150), nullable=True),
    )
    op.create_unique_constraint(
        "uq_inventory_movements_branch_dedupe",
        "inventory_movements",
        ["branch_id", "dedupe_key"],
    )

    op.create_table(
        "ingredients",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("inventory_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("inventory_items.id", ondelete="SET NULL"), unique=True),
        sa.Column("sku", sa.String(50), nullable=False),
        sa.Column("name_lo", sa.String(200), nullable=False),
        sa.Column("name_en", sa.String(200)),
        sa.Column("unit", sa.String(30), nullable=False),
        sa.Column("current_stock", sa.Numeric(12, 3), nullable=False, server_default="0"),
        sa.Column("reorder_level", sa.Numeric(12, 3), nullable=False, server_default="0"),
        sa.Column("cost_per_unit", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("branch_id", "sku", name="uq_ingredients_branch_sku"),
        sa.CheckConstraint("cost_per_unit >= 0", name="ck_ingredients_cost_nonnegative"),
        sa.CheckConstraint("current_stock >= 0", name="ck_ingredients_stock_nonnegative"),
        sa.CheckConstraint("reorder_level >= 0", name="ck_ingredients_reorder_nonnegative"),
    )
    op.create_index("ix_ingredients_restaurant_id", "ingredients", ["restaurant_id"])
    op.create_index("ix_ingredients_branch_id", "ingredients", ["branch_id"])
    op.create_index("ix_ingredients_branch_active", "ingredients", ["branch_id", "is_active"])

    op.create_table(
        "recipes",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("menu_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("menu_items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name_lo", sa.String(200)),
        sa.Column("name_en", sa.String(200)),
        sa.Column("yield_quantity", sa.Numeric(12, 3), nullable=False, server_default="1"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("branch_id", "menu_item_id", name="uq_recipes_branch_menu_item"),
    )
    op.create_index("ix_recipes_restaurant_id", "recipes", ["restaurant_id"])
    op.create_index("ix_recipes_branch_id", "recipes", ["branch_id"])
    op.create_index("ix_recipes_menu_item_id", "recipes", ["menu_item_id"])
    op.create_index("ix_recipes_branch_active", "recipes", ["branch_id", "is_active"])

    op.create_table(
        "recipe_items",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("recipe_id", sa.Uuid(as_uuid=True), sa.ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ingredient_id", sa.Uuid(as_uuid=True), sa.ForeignKey("ingredients.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("unit_cost", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("waste_percentage", sa.Numeric(5, 2), nullable=False, server_default="0"),
        sa.UniqueConstraint("recipe_id", "ingredient_id", name="uq_recipe_items_recipe_ingredient"),
        sa.CheckConstraint("quantity > 0", name="ck_recipe_items_quantity_positive"),
        sa.CheckConstraint("waste_percentage BETWEEN 0 AND 100", name="ck_recipe_items_waste_bounds"),
        sa.CheckConstraint("unit_cost >= 0", name="ck_recipe_items_cost_nonnegative"),
    )
    op.create_index("ix_recipe_items_recipe_id", "recipe_items", ["recipe_id"])
    op.create_index("ix_recipe_items_ingredient_id", "recipe_items", ["ingredient_id"])

    op.create_table(
        "cash_shifts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("shift_number", sa.String(40), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("opening_cash", sa.Numeric(12, 2), nullable=False),
        sa.Column("closing_cash", sa.Numeric(12, 2)),
        sa.Column("expected_cash", sa.Numeric(12, 2)),
        sa.Column("counted_cash", sa.Numeric(12, 2)),
        sa.Column("variance_cash", sa.Numeric(12, 2)),
        sa.Column("opening_note", sa.String(500)),
        sa.Column("closing_note", sa.String(500)),
        sa.Column("opened_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("closed_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("branch_id", "shift_number", name="uq_cash_shifts_branch_number"),
        sa.CheckConstraint("opening_cash >= 0", name="ck_cash_shift_opening_nonnegative"),
        sa.CheckConstraint("closing_cash >= 0", name="ck_cash_shift_closing_nonnegative"),
        sa.CheckConstraint("status IN ('open', 'closed')", name="ck_cash_shift_status"),
    )
    op.create_index("ix_cash_shifts_restaurant_id", "cash_shifts", ["restaurant_id"])
    op.create_index("ix_cash_shifts_branch_id", "cash_shifts", ["branch_id"])
    op.create_index("ix_cash_shifts_branch_status_opened", "cash_shifts", ["branch_id", "status", "opened_at"])

    op.create_table(
        "cash_transactions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("shift_id", sa.Uuid(as_uuid=True), sa.ForeignKey("cash_shifts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("transaction_type", sa.String(20), nullable=False),
        sa.Column("direction", sa.String(10), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("dedupe_key", sa.String(150)),
        sa.Column("reference_type", sa.String(50)),
        sa.Column("reference_id", sa.Uuid(as_uuid=True)),
        sa.Column("reason", sa.String(500)),
        sa.Column("created_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("shift_id", "dedupe_key", name="uq_cash_transactions_shift_dedupe"),
        sa.CheckConstraint("amount >= 0", name="ck_cash_transactions_amount_nonnegative"),
        sa.CheckConstraint(
            "transaction_type IN ('opening', 'cash_sale', 'cash_in', 'cash_out', 'refund', 'adjustment')",
            name="ck_cash_transactions_type",
        ),
    )
    op.create_index("ix_cash_transactions_restaurant_id", "cash_transactions", ["restaurant_id"])
    op.create_index("ix_cash_transactions_branch_id", "cash_transactions", ["branch_id"])
    op.create_index("ix_cash_transactions_shift_id", "cash_transactions", ["shift_id"])
    op.create_index("ix_cash_transactions_shift_created", "cash_transactions", ["shift_id", "created_at"])

    op.create_table(
        "cash_reconciliations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("shift_id", sa.Uuid(as_uuid=True), sa.ForeignKey("cash_shifts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("expected_cash", sa.Numeric(12, 2), nullable=False),
        sa.Column("counted_cash", sa.Numeric(12, 2), nullable=False),
        sa.Column("variance_cash", sa.Numeric(12, 2), nullable=False),
        sa.Column("note", sa.String(500)),
        sa.Column("reconciled_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("shift_id", name="uq_cash_reconciliations_shift"),
    )
    op.create_index("ix_cash_reconciliations_restaurant_id", "cash_reconciliations", ["restaurant_id"])
    op.create_index("ix_cash_reconciliations_branch_id", "cash_reconciliations", ["branch_id"])
    op.create_index("ix_cash_reconciliations_reconciled_at", "cash_reconciliations", ["reconciled_at"])

    op.create_table(
        "payment_attempts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("order_id", sa.Uuid(as_uuid=True), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("operation_key", sa.String(150), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="processing"),
        sa.Column("result_payment_id", sa.Uuid(as_uuid=True), sa.ForeignKey("order_payments.id", ondelete="SET NULL")),
        sa.Column("error_detail", sa.String(500)),
        sa.Column("created_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("restaurant_id", "operation_key", name="uq_payment_attempts_restaurant_key"),
        sa.CheckConstraint("status IN ('processing', 'completed', 'failed')", name="ck_payment_attempt_status"),
    )
    op.create_index("ix_payment_attempts_restaurant_id", "payment_attempts", ["restaurant_id"])
    op.create_index("ix_payment_attempts_branch_id", "payment_attempts", ["branch_id"])
    op.create_index("ix_payment_attempts_order_status", "payment_attempts", ["order_id", "status"])

    op.create_table(
        "refunds",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("order_id", sa.Uuid(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("payment_id", sa.Uuid(as_uuid=True), sa.ForeignKey("order_payments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("operation_key", sa.String(150), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="completed"),
        sa.Column("reference_no", sa.String(100)),
        sa.Column("refunded_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("refunded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("operation_key", name="uq_refunds_operation_key"),
        sa.CheckConstraint("amount >= 0", name="ck_refunds_amount_nonnegative"),
        sa.CheckConstraint("status IN ('pending', 'completed', 'failed')", name="ck_refunds_status"),
    )
    op.create_index("ix_refunds_restaurant_id", "refunds", ["restaurant_id"])
    op.create_index("ix_refunds_branch_id", "refunds", ["branch_id"])
    op.create_index("ix_refunds_order_status", "refunds", ["order_id", "status"])

    op.create_table(
        "refund_items",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("refund_id", sa.Uuid(as_uuid=True), sa.ForeignKey("refunds.id", ondelete="CASCADE"), nullable=False),
        sa.Column("order_item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("order_items.id", ondelete="RESTRICT")),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.CheckConstraint("quantity >= 0", name="ck_refund_items_quantity_nonnegative"),
        sa.CheckConstraint("amount >= 0", name="ck_refund_items_amount_nonnegative"),
    )
    op.create_index("ix_refund_items_refund_id", "refund_items", ["refund_id"])
    op.create_index("ix_refund_items_refund_order_item", "refund_items", ["refund_id", "order_item_id"])

    op.create_table(
        "idempotency_records",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("scope", sa.String(100), nullable=False),
        sa.Column("operation_key", sa.String(150), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("result_entity_type", sa.String(100)),
        sa.Column("result_entity_id", sa.Uuid(as_uuid=True)),
        sa.Column("response_snapshot", sa.JSON()),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("scope", "operation_key", name="uq_idempotency_scope_key"),
    )
    op.create_index("ix_idempotency_records_scope_expires", "idempotency_records", ["scope", "expires_at"])

    op.create_table(
        "delivery_addresses",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="SET NULL")),
        sa.Column("customer_id", sa.Uuid(as_uuid=True), sa.ForeignKey("customers.id", ondelete="SET NULL")),
        sa.Column("order_id", sa.Uuid(as_uuid=True), sa.ForeignKey("orders.id", ondelete="SET NULL"), unique=True),
        sa.Column("label", sa.String(100)),
        sa.Column("recipient_name", sa.String(200)),
        sa.Column("phone", sa.String(50)),
        sa.Column("address_line1", sa.String(300), nullable=False),
        sa.Column("address_line2", sa.String(300)),
        sa.Column("village", sa.String(100)),
        sa.Column("district", sa.String(100)),
        sa.Column("province", sa.String(100)),
        sa.Column("postal_code", sa.String(20)),
        sa.Column("latitude", sa.Numeric(9, 6)),
        sa.Column("longitude", sa.Numeric(9, 6)),
        sa.Column("delivery_instructions", sa.Text()),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90", name="ck_delivery_address_latitude"),
        sa.CheckConstraint("longitude BETWEEN -180 AND 180", name="ck_delivery_address_longitude"),
    )
    op.create_index("ix_delivery_addresses_restaurant_id", "delivery_addresses", ["restaurant_id"])
    op.create_index("ix_delivery_addresses_customer", "delivery_addresses", ["customer_id"])
    op.create_index("ix_delivery_addresses_branch_id", "delivery_addresses", ["branch_id"])
    op.create_index("ix_delivery_addresses_order", "delivery_addresses", ["order_id"])


def downgrade() -> None:
    op.drop_table("delivery_addresses")
    op.drop_table("idempotency_records")
    op.drop_table("refund_items")
    op.drop_table("refunds")
    op.drop_table("payment_attempts")
    op.drop_table("cash_reconciliations")
    op.drop_table("cash_transactions")
    op.drop_table("cash_shifts")
    op.drop_table("recipe_items")
    op.drop_table("recipes")
    op.drop_table("ingredients")
    op.drop_constraint("uq_inventory_movements_branch_dedupe", "inventory_movements", type_="unique")
    op.drop_column("inventory_movements", "dedupe_key")
    op.drop_constraint("ck_orders_payment_status", "orders", type_="check")
    op.create_check_constraint(
        "ck_orders_payment_status",
        "orders",
        "payment_status IN ('unpaid', 'partially_paid', 'paid', 'refunded')",
    )
