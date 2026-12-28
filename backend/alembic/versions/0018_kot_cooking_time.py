"""kitchen tickets: when cooking started (ready and served times were already kept)

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-27 16:30:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0018'
down_revision: str | None = '0017'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('kots') as batch:
        batch.add_column(sa.Column('cooking_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('kots') as batch:
        batch.drop_column('cooking_at')
