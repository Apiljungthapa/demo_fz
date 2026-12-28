"""accounts: a type (owner, manager, reception, waiter, store) and a list of the parts each may open

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-22 14:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0011'
down_revision: str | None = '0010'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# What every staff account could already open before types existed (nobody loses or gains access on upgrade).
LEGACY_STAFF = ["dashboard", "reports", "bookings", "frontdesk", "pos", "stock", "account"]


def upgrade() -> None:
    with op.batch_alter_table('admin_users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('user_type', sa.String(length=20), nullable=False, server_default='owner'))
        batch_op.add_column(sa.Column('permissions', sa.JSON(), nullable=True))
    users = sa.table('admin_users', sa.column('role', sa.String), sa.column('user_type', sa.String), sa.column('permissions', sa.JSON))
    op.execute(users.update().where(users.c.role == 'staff').values(user_type='reception', permissions=LEGACY_STAFF))


def downgrade() -> None:
    with op.batch_alter_table('admin_users', schema=None) as batch_op:
        batch_op.drop_column('permissions')
        batch_op.drop_column('user_type')
