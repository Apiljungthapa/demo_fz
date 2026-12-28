"""attendance as shifts paired from scans, for a hotel that works around the clock

Every scan is kept (attendance_scans). Attendance records become shifts: scans pair in order (in, out, in, out...),
so a night shift is one record on the day it started, and a person can have more than one shift a day. The old
"one record per person per day" rule goes; a shift whose check-out never came is marked missed_checkout.

Existing check-ins and check-outs are copied into attendance_scans, so nothing that was recorded is lost.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-27 10:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = '0016'
down_revision: str | None = '0015'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UTC_DATETIME = sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")
TABLE = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"}


def upgrade() -> None:
    op.create_table('attendance_scans',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('at', UTC_DATETIME, nullable=False),
    sa.Column('source', sa.String(length=10), nullable=False),
    sa.Column('ignored', sa.Boolean(), nullable=False, server_default=sa.false()),
    sa.Column('created_at', UTC_DATETIME, nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['biometric_users.id'], name=op.f('fk_attendance_scans_user_id_biometric_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_attendance_scans')),
    sa.UniqueConstraint('user_id', 'at', name='uq_attendance_scans_user_at'),
    **TABLE
    )
    # The new index comes first: on MySQL the old unique key is also the index behind the user_id foreign key,
    # and it can only be dropped once another index starts with user_id.
    op.create_index('ix_attendance_records_user_check_in', 'attendance_records', ['user_id', 'check_in'], unique=False)
    with op.batch_alter_table('attendance_records') as batch:
        batch.drop_constraint('uq_attendance_records_user_day', type_='unique')
        batch.add_column(sa.Column('missed_checkout', sa.Boolean(), nullable=False, server_default=sa.false()))

    op.execute(
        "INSERT INTO attendance_scans (user_id, at, source, ignored, created_at) "
        "SELECT user_id, check_in, source, 0 = 1, check_in FROM attendance_records"
    )
    op.execute(
        "INSERT INTO attendance_scans (user_id, at, source, ignored, created_at) "
        "SELECT user_id, check_out, source, 0 = 1, check_out FROM attendance_records "
        "WHERE check_out IS NOT NULL AND check_out <> check_in"
    )


def downgrade() -> None:
    # Back to one record per person per day: keep each person's earliest shift of a day.
    op.execute(
        "DELETE FROM attendance_records WHERE id NOT IN ("
        " SELECT id FROM (SELECT MIN(id) AS id FROM attendance_records GROUP BY user_id, day) AS keep)"
    )
    with op.batch_alter_table('attendance_records') as batch:
        batch.drop_column('missed_checkout')
        batch.create_unique_constraint('uq_attendance_records_user_day', ['user_id', 'day'])
    op.drop_index('ix_attendance_records_user_check_in', table_name='attendance_records')
    op.drop_table('attendance_scans')
