"""a leaving time agreed with each guest (late check-out), and the live-events table that tells open screens about changes

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-24 10:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0013'
down_revision: str | None = '0012'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('bookings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('departure_time', sa.String(length=5), nullable=False, server_default=''))
    op.create_table(
        'live_events',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
        sa.Column('topics', sa.String(length=255), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_live_events')),
    )


def downgrade() -> None:
    op.drop_table('live_events')
    with op.batch_alter_table('bookings', schema=None) as batch_op:
        batch_op.drop_column('departure_time')
