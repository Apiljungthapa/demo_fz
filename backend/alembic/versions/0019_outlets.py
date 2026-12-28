"""restaurants and cafes of the hotel (outlets), and which one a table and a bill belong to

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-27 17:30:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0019'
down_revision: str | None = '0018'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"}


def upgrade() -> None:
    op.create_table('outlets',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('name_ne', sa.String(length=120), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_outlets')),
    sa.UniqueConstraint('name', name=op.f('uq_outlets_name')),
    **TABLE
    )
    with op.batch_alter_table('dining_tables') as batch:
        batch.add_column(sa.Column('outlet_id', sa.Integer(), nullable=True))
        batch.create_foreign_key(op.f('fk_dining_tables_outlet_id_outlets'), 'outlets', ['outlet_id'], ['id'], ondelete='SET NULL')
    with op.batch_alter_table('orders') as batch:
        batch.add_column(sa.Column('outlet_id', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('outlet_name', sa.String(length=100), nullable=False, server_default=''))
        batch.create_foreign_key(op.f('fk_orders_outlet_id_outlets'), 'outlets', ['outlet_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    with op.batch_alter_table('orders') as batch:
        batch.drop_constraint(op.f('fk_orders_outlet_id_outlets'), type_='foreignkey')
        batch.drop_column('outlet_name')
        batch.drop_column('outlet_id')
    with op.batch_alter_table('dining_tables') as batch:
        batch.drop_constraint(op.f('fk_dining_tables_outlet_id_outlets'), type_='foreignkey')
        batch.drop_column('outlet_id')
    op.drop_table('outlets')
