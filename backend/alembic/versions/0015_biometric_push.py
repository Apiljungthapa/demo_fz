"""biometric push mode (ADMS): devices that connect to the website themselves

A device gets a mode (pull or push) and, for push, its serial number instead of an address.
Commands for push devices (add, rename or delete a person) wait in biometric_commands until the device asks.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-26 12:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = '0015'
down_revision: str | None = '0014'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UTC_DATETIME = sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")
TABLE = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"}


def upgrade() -> None:
    with op.batch_alter_table('biometric_devices') as batch:
        batch.add_column(sa.Column('mode', sa.String(length=10), nullable=False, server_default='pull'))
        batch.add_column(sa.Column('serial_number', sa.String(length=50), nullable=True))
        batch.alter_column('ip_address', existing_type=sa.String(length=255), nullable=True)
        batch.create_unique_constraint('uq_biometric_devices_serial_number', ['serial_number'])
    op.create_table('biometric_commands',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('command', sa.Text(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('return_code', sa.Integer(), nullable=True),
    sa.Column('created_at', UTC_DATETIME, nullable=False),
    sa.Column('sent_at', UTC_DATETIME, nullable=True),
    sa.Column('done_at', UTC_DATETIME, nullable=True),
    sa.ForeignKeyConstraint(['device_id'], ['biometric_devices.id'], name=op.f('fk_biometric_commands_device_id_biometric_devices'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_biometric_commands')),
    **TABLE
    )
    op.create_index('ix_biometric_commands_device_status', 'biometric_commands', ['device_id', 'status'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_biometric_commands_device_status', table_name='biometric_commands')
    op.drop_table('biometric_commands')
    op.execute("DELETE FROM biometric_devices WHERE mode = 'push'")
    with op.batch_alter_table('biometric_devices') as batch:
        batch.drop_constraint('uq_biometric_devices_serial_number', type_='unique')
        batch.alter_column('ip_address', existing_type=sa.String(length=255), nullable=False)
        batch.drop_column('serial_number')
        batch.drop_column('mode')
