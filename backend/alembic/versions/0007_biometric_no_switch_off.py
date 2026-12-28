"""Biometric users can no longer be switched off: people are only added or deleted.

The next device sync clears any "disabled" mark left on the device by the old switch-off
(on some ZKTeco firmware that mark locked the device menu).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-20
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0007'
down_revision: str | None = '0006'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('biometric_users') as batch:
        batch.drop_column('is_active')


def downgrade() -> None:
    with op.batch_alter_table('biometric_users') as batch:
        batch.add_column(sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()))
