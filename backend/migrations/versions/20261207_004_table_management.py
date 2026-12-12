"""table management

Revision ID: 20261207_004
Revises: 20261207_003
Create Date: 2026-12-07
"""
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa

revision: str = "20261207_004"
down_revision: Union[str, None] = "20261207_003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "branches",
        sa.Column("cleaning_after_checkout", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    op.create_table(
        "dining_areas",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("floor_name_lo", sa.String(100), nullable=False),
        sa.Column("floor_name_en", sa.String(100), nullable=False),
        sa.Column("name_lo", sa.String(100), nullable=False),
        sa.Column("name_en", sa.String(100), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("id", "branch_id", name="uq_dining_area_id_branch"),
        sa.UniqueConstraint(
            "branch_id",
            "floor_name_en",
            "name_en",
            name="uq_dining_area_branch_floor_name",
        ),
    )
    op.create_index("ix_dining_areas_branch_id", "dining_areas", ["branch_id"])

    op.create_table(
        "dining_tables",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("area_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("table_number", sa.String(30), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="available"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["area_id", "branch_id"],
            ["dining_areas.id", "dining_areas.branch_id"],
            name="fk_dining_table_area_branch",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("branch_id", "table_number", name="uq_dining_table_branch_number"),
        sa.CheckConstraint("capacity BETWEEN 1 AND 50", name="ck_dining_table_capacity"),
        sa.CheckConstraint(
            "status IN ('available', 'occupied', 'reserved', 'cleaning')",
            name="ck_dining_table_status",
        ),
    )
    op.create_index("ix_dining_tables_branch_status", "dining_tables", ["branch_id", "status"])
    op.create_index("ix_dining_tables_area_id", "dining_tables", ["area_id"])

    op.create_table(
        "dining_table_sessions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("table_id", sa.Uuid(as_uuid=True), sa.ForeignKey("dining_tables.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("customer_name", sa.String(200)),
        sa.Column("customer_phone", sa.String(50)),
        sa.Column("party_size", sa.Integer(), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("opened_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("closed_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.CheckConstraint("party_size BETWEEN 1 AND 50", name="ck_dining_table_session_party_size"),
    )
    op.create_index("ix_dining_table_sessions_table_id", "dining_table_sessions", ["table_id"])
    op.create_index(
        "uq_dining_table_sessions_active_table",
        "dining_table_sessions",
        ["table_id"],
        unique=True,
        postgresql_where=sa.text("closed_at IS NULL"),
        sqlite_where=sa.text("closed_at IS NULL"),
    )

    op.create_table(
        "dining_table_status_history",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("table_id", sa.Uuid(as_uuid=True), sa.ForeignKey("dining_tables.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), sa.ForeignKey("dining_table_sessions.id", ondelete="RESTRICT")),
        sa.Column("from_status", sa.String(20)),
        sa.Column("to_status", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(500)),
        sa.Column("changed_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_dining_table_status_history_table_id", "dining_table_status_history", ["table_id"])

    op.create_table(
        "dining_table_session_history",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("session_id", sa.Uuid(as_uuid=True), sa.ForeignKey("dining_table_sessions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("from_table_id", sa.Uuid(as_uuid=True), sa.ForeignKey("dining_tables.id", ondelete="RESTRICT")),
        sa.Column("to_table_id", sa.Uuid(as_uuid=True), sa.ForeignKey("dining_tables.id", ondelete="RESTRICT")),
        sa.Column("actor_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_dining_table_session_history_session_id", "dining_table_session_history", ["session_id"])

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
    for code, name in (("tables.view", "View dining tables"), ("tables.manage", "Manage dining tables")):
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
            permission_table.c.code.in_(("tables.view", "tables.manage"))
        )
    ).all()
    if permission_ids:
        connection.execute(
            role_permission_table.delete().where(
                role_permission_table.c.permission_id.in_(permission_ids)
            )
        )
        connection.execute(permission_table.delete().where(permission_table.c.id.in_(permission_ids)))
    op.drop_index("ix_dining_table_session_history_session_id", table_name="dining_table_session_history")
    op.drop_table("dining_table_session_history")
    op.drop_index("ix_dining_table_status_history_table_id", table_name="dining_table_status_history")
    op.drop_table("dining_table_status_history")
    op.drop_index("uq_dining_table_sessions_active_table", table_name="dining_table_sessions")
    op.drop_index("ix_dining_table_sessions_table_id", table_name="dining_table_sessions")
    op.drop_table("dining_table_sessions")
    op.drop_index("ix_dining_tables_area_id", table_name="dining_tables")
    op.drop_index("ix_dining_tables_branch_status", table_name="dining_tables")
    op.drop_table("dining_tables")
    op.drop_index("ix_dining_areas_branch_id", table_name="dining_areas")
    op.drop_table("dining_areas")
    op.drop_column("branches", "cleaning_after_checkout")
