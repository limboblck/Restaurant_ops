"""align identity schema metadata

Revision ID: 20261206_002
Revises: 20261206_001
Create Date: 2026-12-06
"""
from typing import Sequence, Union

from alembic import op

revision: str = "20261206_002"
down_revision: Union[str, None] = "20261206_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_users_email")


def downgrade() -> None:
    op.execute("CREATE INDEX IF NOT EXISTS ix_users_email ON users (email)")
