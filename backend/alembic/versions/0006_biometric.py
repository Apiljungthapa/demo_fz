"""Biometric devices, their users and attendance.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-20
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = '0006'
down_revision: str | None = '0005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UTC_DATETIME = sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")
TABLE = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"}


def upgrade() -> None:
    op.create_table('biometric_devices',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('ip_address', sa.String(length=255), nullable=False),
    sa.Column('port', sa.Integer(), nullable=False),
    sa.Column('location', sa.String(length=100), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('last_seen_at', UTC_DATETIME, nullable=True),
    sa.Column('last_sync_at', UTC_DATETIME, nullable=True),
    sa.Column('last_error', sa.String(length=300), nullable=False),
    sa.Column('created_at', UTC_DATETIME, nullable=False),
    sa.Column('updated_at', UTC_DATETIME, nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_biometric_devices')),
    sa.UniqueConstraint('ip_address', 'port', name='uq_biometric_devices_address'),
    **TABLE
    )
    op.create_table('biometric_users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('device_uid', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('on_device', sa.Boolean(), nullable=False),
    sa.Column('created_at', UTC_DATETIME, nullable=False),
    sa.Column('updated_at', UTC_DATETIME, nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['biometric_devices.id'], name=op.f('fk_biometric_users_device_id_biometric_devices'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_biometric_users')),
    sa.UniqueConstraint('device_id', 'device_uid', name='uq_biometric_users_device_uid'),
    **TABLE
    )
    op.create_index('ix_biometric_users_name', 'biometric_users', ['name'], unique=False)
    op.create_table('attendance_records',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('check_in', UTC_DATETIME, nullable=False),
    sa.Column('check_out', UTC_DATETIME, nullable=True),
    sa.Column('source', sa.String(length=10), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['biometric_users.id'], name=op.f('fk_attendance_records_user_id_biometric_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_attendance_records')),
    sa.UniqueConstraint('user_id', 'day', name='uq_attendance_records_user_day'),
    **TABLE
    )
    op.create_index('ix_attendance_records_day', 'attendance_records', ['day'], unique=False)


def downgrade() -> None:
    op.drop_table('attendance_records')
    op.drop_table('biometric_users')
    op.drop_table('biometric_devices')
