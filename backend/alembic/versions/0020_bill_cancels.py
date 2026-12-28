"""cancelling a bill needs the admin's approval: the requests, and a mark on the bill while one waits

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-27 18:30:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0020'
down_revision: str | None = '0019'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"}


def upgrade() -> None:
    op.create_table('bill_cancels',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('ref_id', sa.Integer(), nullable=False),
    sa.Column('bill_no', sa.String(length=30), nullable=True),
    sa.Column('with_bill', sa.String(length=30), nullable=True),
    sa.Column('label', sa.String(length=160), nullable=False),
    sa.Column('amount', sa.Double(), nullable=False),
    sa.Column('refund', sa.Double(), nullable=False),
    sa.Column('restocked', sa.Boolean(), nullable=False),
    sa.Column('reason', sa.String(length=200), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('requested_by', sa.Integer(), nullable=True),
    sa.Column('requested_name', sa.String(length=120), nullable=False),
    sa.Column('requested_at', sa.DateTime(), nullable=False),
    sa.Column('decided_by', sa.Integer(), nullable=True),
    sa.Column('decided_name', sa.String(length=120), nullable=False),
    sa.Column('decided_at', sa.DateTime(), nullable=True),
    sa.Column('decision_note', sa.String(length=200), nullable=False),
    sa.ForeignKeyConstraint(['decided_by'], ['admin_users.id'], name=op.f('fk_bill_cancels_decided_by_admin_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['requested_by'], ['admin_users.id'], name=op.f('fk_bill_cancels_requested_by_admin_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_bill_cancels')),
    **TABLE
    )
    op.create_index(op.f('ix_bill_cancels_ref_id'), 'bill_cancels', ['ref_id'])
    op.create_index(op.f('ix_bill_cancels_status'), 'bill_cancels', ['status'])
    for table in ('orders', 'stays'):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column('cancel_requested', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    for table in ('stays', 'orders'):
        with op.batch_alter_table(table) as batch:
            batch.drop_column('cancel_requested')
    op.drop_table('bill_cancels')
