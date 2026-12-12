"""kitchen display workflow

Revision ID: 20261207_007
Revises: 20261207_006
Create Date: 2026-12-07
"""
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261207_007"
down_revision: Union[str, None] = "20261207_006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "branches",
        sa.Column("kitchen_delay_threshold_minutes", sa.Integer(), nullable=False, server_default="20"),
    )
    op.add_column(
        "kitchen_tickets",
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
    )
    op.create_index(
        "ix_kitchen_tickets_station_status_created",
        "kitchen_tickets",
        ["station_id", "status", "created_at"],
    )
    op.create_check_constraint(
        "ck_kitchen_ticket_status",
        "kitchen_tickets",
        "status IN ('pending', 'acknowledged', 'preparing', 'ready', 'served', 'cancelled')",
    )
    op.add_column(
        "kitchen_ticket_items",
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
    )
    op.add_column("kitchen_ticket_items", sa.Column("action_reason", sa.String(length=500), nullable=True))
    op.create_index(
        "ix_kitchen_ticket_items_ticket_status",
        "kitchen_ticket_items",
        ["ticket_id", "status"],
    )
    op.create_check_constraint(
        "ck_kitchen_ticket_item_action",
        "kitchen_ticket_items",
        "action IN ('add', 'void')",
    )
    op.create_check_constraint(
        "ck_kitchen_ticket_item_status",
        "kitchen_ticket_items",
        "status IN ('pending', 'acknowledged', 'preparing', 'ready', 'served', 'cancelled')",
    )
    op.execute("UPDATE kitchen_ticket_items SET status = 'cancelled' WHERE action = 'void'")
    op.execute(
        "UPDATE kitchen_ticket_items SET action_reason = 'Order item changed or removed' WHERE action = 'void'"
    )
    op.execute(
        """
        UPDATE kitchen_tickets t
        SET status = 'cancelled'
        WHERE EXISTS (SELECT 1 FROM kitchen_ticket_items i WHERE i.ticket_id = t.id)
          AND NOT EXISTS (
              SELECT 1 FROM kitchen_ticket_items i
              WHERE i.ticket_id = t.id AND i.action = 'add'
          )
        """
    )

    op.create_table(
        "menu_category_kitchen_stations",
        sa.Column("category_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("station_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["menu_categories.id"],
            name="menu_category_kitchen_stations_category_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branches.id"],
            name="menu_category_kitchen_stations_branch_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["station_id", "branch_id"],
            ["kitchen_stations.id", "kitchen_stations.branch_id"],
            name="fk_menu_category_kitchen_station_station_branch",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("category_id", "branch_id"),
    )

    op.create_table(
        "kitchen_station_users",
        sa.Column("station_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["station_id", "branch_id"],
            ["kitchen_stations.id", "kitchen_stations.branch_id"],
            name="fk_kitchen_station_user_station_branch",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "branch_id"],
            ["user_branches.user_id", "user_branches.branch_id"],
            name="fk_kitchen_station_user_user_branch",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("station_id", "user_id"),
    )

    op.create_table(
        "kitchen_ticket_status_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ticket_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_status", sa.String(length=20), nullable=True),
        sa.Column("to_status", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("changed_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["ticket_id"], ["kitchen_tickets.id"], name="kitchen_ticket_status_history_ticket_id_fkey", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["changed_by"], ["users.id"], name="kitchen_ticket_status_history_changed_by_fkey", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_kitchen_ticket_status_history_ticket_created",
        "kitchen_ticket_status_history",
        ["ticket_id", "created_at"],
    )

    op.create_table(
        "kitchen_item_status_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ticket_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_status", sa.String(length=20), nullable=True),
        sa.Column("to_status", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("changed_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["ticket_item_id"],
            ["kitchen_ticket_items.id"],
            name="kitchen_item_status_history_ticket_item_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["changed_by"], ["users.id"], name="kitchen_item_status_history_changed_by_fkey", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_kitchen_item_status_history_item_created",
        "kitchen_item_status_history",
        ["ticket_item_id", "created_at"],
    )

    op.create_table(
        "kitchen_notifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("ticket_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("ticket_item_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("dedupe_key", sa.String(length=150), nullable=False),
        sa.Column("message", sa.String(length=500), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="kitchen_notifications_user_id_fkey", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name="kitchen_notifications_branch_id_fkey", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], name="kitchen_notifications_order_id_fkey", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["ticket_id"], ["kitchen_tickets.id"], name="kitchen_notifications_ticket_id_fkey", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["ticket_item_id"],
            ["kitchen_ticket_items.id"],
            name="kitchen_notifications_ticket_item_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "dedupe_key", name="uq_kitchen_notification_user_dedupe"),
    )
    op.create_index(
        "ix_kitchen_notifications_user_created",
        "kitchen_notifications",
        ["user_id", "created_at"],
    )

    op.create_table(
        "kitchen_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("station_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name="kitchen_events_branch_id_fkey", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["station_id"], ["kitchen_stations.id"], name="kitchen_events_station_id_fkey", ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_kitchen_events_branch_id", "kitchen_events", ["branch_id", "id"])
    op.create_index("ix_kitchen_events_station_id", "kitchen_events", ["station_id", "id"])

    connection = op.get_bind()
    ticket_rows = connection.execute(
        sa.text("SELECT id, status, submitted_by, created_at FROM kitchen_tickets")
    ).mappings()
    history_table = sa.table(
        "kitchen_ticket_status_history",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("ticket_id", postgresql.UUID(as_uuid=True)),
        sa.column("from_status", sa.String()),
        sa.column("to_status", sa.String()),
        sa.column("changed_by", postgresql.UUID(as_uuid=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    op.bulk_insert(
        history_table,
        [
            {
                "id": uuid.uuid4(),
                "ticket_id": row["id"],
                "from_status": None,
                "to_status": row["status"],
                "changed_by": row["submitted_by"],
                "created_at": row["created_at"],
            }
            for row in ticket_rows
        ],
    )

    item_rows = connection.execute(
        sa.text(
            """
            SELECT i.id, i.ticket_id, i.status, t.submitted_by, i.created_at
            FROM kitchen_ticket_items i
            JOIN kitchen_tickets t ON t.id = i.ticket_id
            """
        )
    ).mappings()
    item_history_table = sa.table(
        "kitchen_item_status_history",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("ticket_item_id", postgresql.UUID(as_uuid=True)),
        sa.column("from_status", sa.String()),
        sa.column("to_status", sa.String()),
        sa.column("changed_by", postgresql.UUID(as_uuid=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    op.bulk_insert(
        item_history_table,
        [
            {
                "id": uuid.uuid4(),
                "ticket_item_id": row["id"],
                "from_status": None,
                "to_status": row["status"],
                "changed_by": row["submitted_by"],
                "created_at": row["created_at"],
            }
            for row in item_rows
        ],
    )

    permission_id = uuid.uuid4()
    connection.execute(
        sa.text(
            """
            INSERT INTO permissions (id, code, name, created_at, updated_at)
            VALUES (:id, 'kitchen.view', 'View kitchen display', now(), now())
            ON CONFLICT (code) DO NOTHING
            """
        ),
        {"id": permission_id},
    )
    for role_name in ("Super Admin", "Kitchen Staff"):
        connection.execute(
            sa.text(
                """
                INSERT INTO role_permissions (role_id, permission_id)
                SELECT r.id, p.id
                FROM roles r
                JOIN permissions p ON p.code = 'kitchen.view'
                WHERE r.name = :role_name
                ON CONFLICT DO NOTHING
                """
            ),
            {"role_name": role_name},
        )


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(
        sa.text(
            """
            DELETE FROM role_permissions
            WHERE permission_id IN (SELECT id FROM permissions WHERE code = 'kitchen.view')
            """
        )
    )
    connection.execute(sa.text("DELETE FROM permissions WHERE code = 'kitchen.view'"))
    op.drop_index("ix_kitchen_events_station_id", table_name="kitchen_events")
    op.drop_index("ix_kitchen_events_branch_id", table_name="kitchen_events")
    op.drop_table("kitchen_events")
    op.drop_index("ix_kitchen_notifications_user_created", table_name="kitchen_notifications")
    op.drop_table("kitchen_notifications")
    op.drop_index("ix_kitchen_item_status_history_item_created", table_name="kitchen_item_status_history")
    op.drop_table("kitchen_item_status_history")
    op.drop_index("ix_kitchen_ticket_status_history_ticket_created", table_name="kitchen_ticket_status_history")
    op.drop_table("kitchen_ticket_status_history")
    op.drop_table("kitchen_station_users")
    op.drop_table("menu_category_kitchen_stations")
    op.drop_constraint("ck_kitchen_ticket_item_status", "kitchen_ticket_items", type_="check")
    op.drop_constraint("ck_kitchen_ticket_item_action", "kitchen_ticket_items", type_="check")
    op.drop_index("ix_kitchen_ticket_items_ticket_status", table_name="kitchen_ticket_items")
    op.drop_column("kitchen_ticket_items", "action_reason")
    op.drop_column("kitchen_ticket_items", "status")
    op.drop_constraint("ck_kitchen_ticket_status", "kitchen_tickets", type_="check")
    op.drop_index("ix_kitchen_tickets_station_status_created", table_name="kitchen_tickets")
    op.drop_column("kitchen_tickets", "status")
    op.drop_column("branches", "kitchen_delay_threshold_minutes")
