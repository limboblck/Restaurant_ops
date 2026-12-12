"""order revision and cancellation details

Revision ID: 20261207_006
Revises: 20261207_005
Create Date: 2026-12-07
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261207_006"
down_revision: Union[str, None] = "20261207_005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("revision_number", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "orders",
        sa.Column("cancellation_reason", sa.String(500), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("orders", "cancellation_reason")
    op.drop_column("orders", "revision_number")
