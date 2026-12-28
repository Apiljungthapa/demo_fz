"""reservations: expected arrival time, who entered a booking by hand, a reason for cancel / no-show, and the no-show status

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-23 23:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0012'
down_revision: str | None = '0011'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = "status IN ('pending', 'confirmed', 'checked_in', 'checked_out', 'cancelled')"
NEW = "status IN ('pending', 'confirmed', 'checked_in', 'checked_out', 'cancelled', 'no_show')"


def upgrade() -> None:
    with op.batch_alter_table('bookings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('arrival_time', sa.String(length=5), nullable=False, server_default=''))
        batch_op.add_column(sa.Column('status_note', sa.String(length=200), nullable=False, server_default=''))
        batch_op.add_column(sa.Column('created_by', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(batch_op.f('fk_bookings_created_by_admin_users'), 'admin_users', ['created_by'], ['id'], ondelete='SET NULL')
        batch_op.drop_constraint(batch_op.f('ck_bookings_status_valid'), type_='check')
        batch_op.create_check_constraint(batch_op.f('ck_bookings_status_valid'), NEW)


def downgrade() -> None:
    bookings = sa.table('bookings', sa.column('status', sa.String))
    op.execute(bookings.update().where(bookings.c.status == 'no_show').values(status='cancelled'))
    with op.batch_alter_table('bookings', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('ck_bookings_status_valid'), type_='check')
        batch_op.create_check_constraint(batch_op.f('ck_bookings_status_valid'), OLD)
        batch_op.drop_constraint(batch_op.f('fk_bookings_created_by_admin_users'), type_='foreignkey')
        batch_op.drop_column('created_by')
        batch_op.drop_column('status_note')
        batch_op.drop_column('arrival_time')
