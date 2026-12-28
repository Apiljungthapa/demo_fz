"""kitchen order tickets (KOT): what each bill sent to the kitchen, and how far the kitchen is with it

Managers get the new "kitchen" part (they have everything except Settings); others can be ticked under Staff.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-27 12:00:00.000000
"""
import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0017'
down_revision: str | None = '0016'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"}


def _managers(change) -> None:
    users = sa.table('admin_users', sa.column('id', sa.Integer), sa.column('user_type', sa.String), sa.column('permissions', sa.JSON))
    db = op.get_bind()
    for uid, perms in db.execute(sa.select(users.c.id, users.c.permissions).where(users.c.user_type == 'manager')).all():
        if isinstance(perms, str):
            perms = json.loads(perms)
        if perms is not None:
            db.execute(users.update().where(users.c.id == uid).values(permissions=change(perms)))


def upgrade() -> None:
    op.create_table('kots',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('order_id', sa.Integer(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('ready_at', sa.DateTime(), nullable=True),
    sa.Column('served_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], name=op.f('fk_kots_order_id_orders'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['created_by'], ['admin_users.id'], name=op.f('fk_kots_created_by_admin_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_kots')),
    **TABLE
    )
    op.create_index('ix_kots_created_at', 'kots', ['created_at'], unique=False)
    op.create_table('kot_lines',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('kot_id', sa.Integer(), nullable=False),
    sa.Column('order_item_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('name_ne', sa.String(length=100), nullable=False),
    sa.Column('qty', sa.Integer(), nullable=False),
    sa.Column('cancelled_qty', sa.Integer(), nullable=False),
    sa.Column('note', sa.String(length=120), nullable=False),
    sa.ForeignKeyConstraint(['kot_id'], ['kots.id'], name=op.f('fk_kot_lines_kot_id_kots'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['order_item_id'], ['order_items.id'], name=op.f('fk_kot_lines_order_item_id_order_items'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_kot_lines')),
    **TABLE
    )
    with op.batch_alter_table('order_items') as batch:
        batch.add_column(sa.Column('kot_qty', sa.Integer(), nullable=False, server_default='0'))
    _managers(lambda p: p if 'kitchen' in p else [*p, 'kitchen'])


def downgrade() -> None:
    _managers(lambda p: [x for x in p if x != 'kitchen'])
    with op.batch_alter_table('order_items') as batch:
        batch.drop_column('kot_qty')
    op.drop_table('kot_lines')
    op.drop_table('kots')
