"""unified hotel: front desk, POS, stock, payroll

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-21 16:21:30.622156
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

TABLE = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"}

revision: str = '0008'
down_revision: str | None = '0007'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('dining_tables',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=20), nullable=False),
    sa.Column('seats', sa.Integer(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_dining_tables')),
    sa.UniqueConstraint('name', name=op.f('uq_dining_tables_name')),
    **TABLE
    )
    op.create_table('pay_components',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=30), nullable=False),
    sa.Column('name', sa.String(length=60), nullable=False),
    sa.Column('name_ne', sa.String(length=80), nullable=False),
    sa.Column('grp', sa.String(length=12), nullable=False),
    sa.Column('period', sa.String(length=8), nullable=False),
    sa.Column('builtin', sa.Boolean(), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('sort', sa.Integer(), nullable=False),
    sa.Column('note', sa.String(length=300), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pay_components')),
    sa.UniqueConstraint('code', name=op.f('uq_pay_components_code')),
    **TABLE
    )
    op.create_table('pay_profiles',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=20), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('fiscal_year', sa.String(length=10), nullable=False),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pay_profiles')),
    sa.UniqueConstraint('code', name=op.f('uq_pay_profiles_code')),
    **TABLE
    )
    op.create_table('pay_settings',
    sa.Column('key', sa.String(length=40), nullable=False),
    sa.Column('value', sa.String(length=100), nullable=False),
    sa.PrimaryKeyConstraint('key', name=op.f('pk_pay_settings')),
    **TABLE
    )
    op.create_table('pos_counters',
    sa.Column('key', sa.String(length=60), nullable=False),
    sa.Column('value', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('key', name=op.f('pk_pos_counters')),
    **TABLE
    )
    op.create_table('pos_settings',
    sa.Column('key', sa.String(length=60), nullable=False),
    sa.Column('value', sa.Text(), nullable=False),
    sa.PrimaryKeyConstraint('key', name=op.f('pk_pos_settings')),
    **TABLE
    )
    op.create_table('room_charges',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=60), nullable=False),
    sa.Column('name_ne', sa.String(length=80), nullable=False),
    sa.Column('price', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_room_charges')),
    sa.UniqueConstraint('name', name=op.f('uq_room_charges_name')),
    **TABLE
    )
    op.create_table('stock_categories',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=30), nullable=False),
    sa.Column('name_ne', sa.String(length=30), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_stock_categories')),
    sa.UniqueConstraint('name', name=op.f('uq_stock_categories_name')),
    **TABLE
    )
    op.create_table('suppliers',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('phone', sa.String(length=30), nullable=False),
    sa.Column('address', sa.String(length=150), nullable=False),
    sa.Column('pan', sa.String(length=20), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_suppliers')),
    **TABLE
    )
    op.create_table('units',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=15), nullable=False),
    sa.Column('name_ne', sa.String(length=30), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_units')),
    sa.UniqueConstraint('name', name=op.f('uq_units_name')),
    **TABLE
    )
    op.create_table('inv_items',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('name_ne', sa.String(length=100), nullable=False),
    sa.Column('category', sa.String(length=30), nullable=False),
    sa.Column('unit', sa.String(length=15), nullable=False),
    sa.Column('stock', sa.Float(), nullable=False),
    sa.Column('reorder_level', sa.Float(), nullable=False),
    sa.Column('cost', sa.Float(), nullable=False),
    sa.Column('supplier_id', sa.Integer(), nullable=True),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['supplier_id'], ['suppliers.id'], name=op.f('fk_inv_items_supplier_id_suppliers')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_inv_items')),
    **TABLE
    )
    op.create_table('pay_batches',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('filename', sa.String(length=120), nullable=False),
    sa.Column('rows_ok', sa.Integer(), nullable=False),
    sa.Column('rows_bad', sa.Integer(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['admin_users.id'], name=op.f('fk_pay_batches_created_by_admin_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pay_batches')),
    **TABLE
    )
    op.create_table('pay_employees',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=20), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('name_ne', sa.String(length=100), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('biometric_uid', sa.Integer(), nullable=True),
    sa.Column('designation', sa.String(length=60), nullable=False),
    sa.Column('profile_code', sa.String(length=20), nullable=False),
    sa.Column('tax_status', sa.String(length=8), nullable=False),
    sa.Column('gender', sa.String(length=1), nullable=False),
    sa.Column('ssf_member', sa.Boolean(), nullable=False),
    sa.Column('track_attendance', sa.Boolean(), nullable=False),
    sa.Column('monthly_salary', sa.Float(), nullable=False),
    sa.Column('required_daily_hours', sa.Float(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('is_demo', sa.Boolean(), nullable=False),
    sa.Column('note', sa.String(length=200), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['admin_users.id'], name=op.f('fk_pay_employees_user_id_admin_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pay_employees')),
    sa.UniqueConstraint('biometric_uid', name=op.f('uq_pay_employees_biometric_uid')),
    sa.UniqueConstraint('code', name=op.f('uq_pay_employees_code')),
    **TABLE
    )
    op.create_table('pay_params',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('profile_id', sa.Integer(), nullable=False),
    sa.Column('key', sa.String(length=40), nullable=False),
    sa.Column('value', sa.Float(), nullable=False),
    sa.Column('label', sa.String(length=100), nullable=False),
    sa.Column('unit', sa.String(length=6), nullable=False),
    sa.Column('note', sa.String(length=300), nullable=False),
    sa.ForeignKeyConstraint(['profile_id'], ['pay_profiles.id'], name=op.f('fk_pay_params_profile_id_pay_profiles')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pay_params')),
    sa.UniqueConstraint('profile_id', 'key', name=op.f('uq_pay_params_profile_id')),
    **TABLE
    )
    op.create_table('pay_runs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('fiscal_year', sa.String(length=10), nullable=False),
    sa.Column('label', sa.String(length=40), nullable=False),
    sa.Column('period_start', sa.Date(), nullable=False),
    sa.Column('period_end', sa.Date(), nullable=False),
    sa.Column('status', sa.String(length=8), nullable=False),
    sa.Column('config_json', sa.Text(), nullable=False),
    sa.Column('totals_json', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['created_by'], ['admin_users.id'], name=op.f('fk_pay_runs_created_by_admin_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pay_runs')),
    **TABLE
    )
    op.create_table('pay_slabs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('profile_id', sa.Integer(), nullable=False),
    sa.Column('grp', sa.String(length=10), nullable=False),
    sa.Column('seq', sa.Integer(), nullable=False),
    sa.Column('width', sa.Float(), nullable=True),
    sa.Column('rate', sa.Float(), nullable=False),
    sa.Column('label', sa.String(length=30), nullable=False),
    sa.ForeignKeyConstraint(['profile_id'], ['pay_profiles.id'], name=op.f('fk_pay_slabs_profile_id_pay_profiles')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pay_slabs')),
    **TABLE
    )
    op.create_table('pos_payments',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('ref_type', sa.String(length=10), nullable=False),
    sa.Column('ref_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('method', sa.String(length=10), nullable=False),
    sa.Column('amount', sa.Float(), nullable=False),
    sa.Column('reference', sa.String(length=60), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['created_by'], ['admin_users.id'], name=op.f('fk_pos_payments_created_by_admin_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pos_payments')),
    **TABLE
    )
    op.create_table('purchases',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('supplier_id', sa.Integer(), nullable=True),
    sa.Column('invoice_no', sa.String(length=40), nullable=False),
    sa.Column('total', sa.Float(), nullable=False),
    sa.Column('paid', sa.Float(), nullable=False),
    sa.Column('note', sa.String(length=200), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['created_by'], ['admin_users.id'], name=op.f('fk_purchases_created_by_admin_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['supplier_id'], ['suppliers.id'], name=op.f('fk_purchases_supplier_id_suppliers')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_purchases')),
    **TABLE
    )
    op.create_table('room_units',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('number', sa.String(length=10), nullable=False),
    sa.Column('room_type_id', sa.Integer(), nullable=False),
    sa.Column('floor', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=15), nullable=False),
    sa.Column('notes', sa.String(length=200), nullable=False),
    sa.ForeignKeyConstraint(['room_type_id'], ['rooms.id'], name=op.f('fk_room_units_room_type_id_rooms'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_room_units')),
    sa.UniqueConstraint('number', name=op.f('uq_room_units_number')),
    **TABLE
    )
    op.create_table('pay_amounts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('employee_id', sa.Integer(), nullable=False),
    sa.Column('component_id', sa.Integer(), nullable=False),
    sa.Column('amount', sa.Float(), nullable=False),
    sa.Column('source', sa.String(length=10), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['component_id'], ['pay_components.id'], name=op.f('fk_pay_amounts_component_id_pay_components')),
    sa.ForeignKeyConstraint(['employee_id'], ['pay_employees.id'], name=op.f('fk_pay_amounts_employee_id_pay_employees')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pay_amounts')),
    sa.UniqueConstraint('employee_id', 'component_id', name=op.f('uq_pay_amounts_employee_id')),
    **TABLE
    )
    op.create_table('pay_attendance',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('employee_id', sa.Integer(), nullable=False),
    sa.Column('work_date', sa.Date(), nullable=False),
    sa.Column('check_in', sa.DateTime(), nullable=True),
    sa.Column('check_out', sa.DateTime(), nullable=True),
    sa.Column('hours', sa.Float(), nullable=False),
    sa.Column('source', sa.String(length=10), nullable=False),
    sa.Column('batch_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['batch_id'], ['pay_batches.id'], name=op.f('fk_pay_attendance_batch_id_pay_batches')),
    sa.ForeignKeyConstraint(['employee_id'], ['pay_employees.id'], name=op.f('fk_pay_attendance_employee_id_pay_employees')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pay_attendance')),
    sa.UniqueConstraint('employee_id', 'work_date', name=op.f('uq_pay_attendance_employee_id')),
    **TABLE
    )
    op.create_table('pay_run_lines',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('run_id', sa.Integer(), nullable=False),
    sa.Column('employee_id', sa.Integer(), nullable=False),
    sa.Column('employee_name', sa.String(length=100), nullable=False),
    sa.Column('profile_code', sa.String(length=20), nullable=False),
    sa.Column('gross', sa.Float(), nullable=False),
    sa.Column('employee_pf', sa.Float(), nullable=False),
    sa.Column('tax', sa.Float(), nullable=False),
    sa.Column('net', sa.Float(), nullable=False),
    sa.Column('detail_json', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['run_id'], ['pay_runs.id'], name=op.f('fk_pay_run_lines_run_id_pay_runs')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pay_run_lines')),
    **TABLE
    )
    op.create_table('pay_salary_history',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('employee_id', sa.Integer(), nullable=False),
    sa.Column('effective_date', sa.Date(), nullable=False),
    sa.Column('monthly_salary', sa.Float(), nullable=False),
    sa.Column('required_daily_hours', sa.Float(), nullable=False),
    sa.ForeignKeyConstraint(['employee_id'], ['pay_employees.id'], name=op.f('fk_pay_salary_history_employee_id_pay_employees')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pay_salary_history')),
    **TABLE
    )
    op.create_table('purchase_lines',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('purchase_id', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('qty', sa.Float(), nullable=False),
    sa.Column('unit_cost', sa.Float(), nullable=False),
    sa.ForeignKeyConstraint(['item_id'], ['inv_items.id'], name=op.f('fk_purchase_lines_item_id_inv_items')),
    sa.ForeignKeyConstraint(['purchase_id'], ['purchases.id'], name=op.f('fk_purchase_lines_purchase_id_purchases')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_purchase_lines')),
    **TABLE
    )
    op.create_table('recipes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('menu_item_id', sa.Integer(), nullable=False),
    sa.Column('inv_item_id', sa.Integer(), nullable=False),
    sa.Column('qty', sa.Float(), nullable=False),
    sa.ForeignKeyConstraint(['inv_item_id'], ['inv_items.id'], name=op.f('fk_recipes_inv_item_id_inv_items')),
    sa.ForeignKeyConstraint(['menu_item_id'], ['menu_items.id'], name=op.f('fk_recipes_menu_item_id_menu_items'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_recipes')),
    **TABLE
    )
    op.create_table('stock_moves',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('qty', sa.Float(), nullable=False),
    sa.Column('unit_cost', sa.Float(), nullable=False),
    sa.Column('ref', sa.String(length=40), nullable=False),
    sa.Column('note', sa.String(length=200), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['admin_users.id'], name=op.f('fk_stock_moves_created_by_admin_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['item_id'], ['inv_items.id'], name=op.f('fk_stock_moves_item_id_inv_items')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_stock_moves')),
    **TABLE
    )
    op.create_table('stays',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('room_id', sa.Integer(), nullable=False),
    sa.Column('guest_name', sa.String(length=120), nullable=False),
    sa.Column('phone', sa.String(length=30), nullable=False),
    sa.Column('address', sa.String(length=200), nullable=False),
    sa.Column('nationality', sa.String(length=40), nullable=False),
    sa.Column('id_type', sa.String(length=30), nullable=False),
    sa.Column('id_number', sa.String(length=50), nullable=False),
    sa.Column('customer_pan', sa.String(length=20), nullable=False),
    sa.Column('adults', sa.Integer(), nullable=False),
    sa.Column('children', sa.Integer(), nullable=False),
    sa.Column('rate', sa.Float(), nullable=False),
    sa.Column('checkin_at', sa.DateTime(), nullable=False),
    sa.Column('expected_checkout', sa.DateTime(), nullable=False),
    sa.Column('checkout_at', sa.DateTime(), nullable=True),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('discount', sa.Float(), nullable=False),
    sa.Column('notes', sa.String(length=300), nullable=False),
    sa.Column('bill_no', sa.String(length=30), nullable=True),
    sa.Column('fiscal_year', sa.String(length=10), nullable=True),
    sa.Column('nights', sa.Integer(), nullable=False),
    sa.Column('room_total', sa.Float(), nullable=False),
    sa.Column('subtotal', sa.Float(), nullable=False),
    sa.Column('service_charge', sa.Float(), nullable=False),
    sa.Column('vat', sa.Float(), nullable=False),
    sa.Column('grand_total', sa.Float(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('cancel_reason', sa.String(length=200), server_default='', nullable=False),
    sa.Column('cancelled_by', sa.String(length=80), server_default='', nullable=False),
    sa.Column('booking_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['booking_id'], ['bookings.id'], name=op.f('fk_stays_booking_id_bookings'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by'], ['admin_users.id'], name=op.f('fk_stays_created_by_admin_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['room_id'], ['room_units.id'], name=op.f('fk_stays_room_id_room_units')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_stays')),
    sa.UniqueConstraint('booking_id', name=op.f('uq_stays_booking_id')),
    **TABLE
    )
    op.create_table('folio_items',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('stay_id', sa.Integer(), nullable=False),
    sa.Column('description', sa.String(length=120), nullable=False),
    sa.Column('qty', sa.Float(), nullable=False),
    sa.Column('price', sa.Float(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['stay_id'], ['stays.id'], name=op.f('fk_folio_items_stay_id_stays')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_folio_items')),
    **TABLE
    )
    op.create_table('orders',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('table_id', sa.Integer(), nullable=True),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('stay_id', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('customer', sa.String(length=100), nullable=False),
    sa.Column('customer_pan', sa.String(length=20), nullable=False),
    sa.Column('note', sa.String(length=200), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('closed_at', sa.DateTime(), nullable=True),
    sa.Column('subtotal', sa.Float(), nullable=False),
    sa.Column('discount', sa.Float(), nullable=False),
    sa.Column('service_charge', sa.Float(), nullable=False),
    sa.Column('vat', sa.Float(), nullable=False),
    sa.Column('total', sa.Float(), nullable=False),
    sa.Column('bill_no', sa.String(length=30), nullable=True),
    sa.Column('fiscal_year', sa.String(length=10), nullable=True),
    sa.ForeignKeyConstraint(['created_by'], ['admin_users.id'], name=op.f('fk_orders_created_by_admin_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['stay_id'], ['stays.id'], name=op.f('fk_orders_stay_id_stays')),
    sa.ForeignKeyConstraint(['table_id'], ['dining_tables.id'], name=op.f('fk_orders_table_id_dining_tables')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_orders')),
    **TABLE
    )
    op.create_table('order_items',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('order_id', sa.Integer(), nullable=False),
    sa.Column('menu_item_id', sa.Integer(), nullable=True),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('name_ne', sa.String(length=100), nullable=False),
    sa.Column('price', sa.Float(), nullable=False),
    sa.Column('qty', sa.Integer(), nullable=False),
    sa.Column('note', sa.String(length=120), nullable=False),
    sa.Column('cancelled', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['menu_item_id'], ['menu_items.id'], name=op.f('fk_order_items_menu_item_id_menu_items'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], name=op.f('fk_order_items_order_id_orders')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_order_items')),
    **TABLE
    )
    with op.batch_alter_table('bookings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('unit_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(batch_op.f('fk_bookings_unit_id_room_units'), 'room_units', ['unit_id'], ['id'], ondelete='SET NULL')

    with op.batch_alter_table('menu_items', schema=None) as batch_op:
        batch_op.add_column(sa.Column('name_ne', sa.String(length=100), server_default='', nullable=False))



def downgrade() -> None:
    with op.batch_alter_table('menu_items', schema=None) as batch_op:
        batch_op.drop_column('name_ne')

    with op.batch_alter_table('bookings', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('fk_bookings_unit_id_room_units'), type_='foreignkey')
        batch_op.drop_column('unit_id')

    op.drop_table('order_items')
    op.drop_table('orders')
    op.drop_table('folio_items')
    op.drop_table('stays')
    op.drop_table('stock_moves')
    op.drop_table('recipes')
    op.drop_table('purchase_lines')
    op.drop_table('pay_salary_history')
    op.drop_table('pay_run_lines')
    op.drop_table('pay_attendance')
    op.drop_table('pay_amounts')
    op.drop_table('room_units')
    op.drop_table('purchases')
    op.drop_table('pos_payments')
    op.drop_table('pay_slabs')
    op.drop_table('pay_runs')
    op.drop_table('pay_params')
    op.drop_table('pay_employees')
    op.drop_table('pay_batches')
    op.drop_table('inv_items')
    op.drop_table('units')
    op.drop_table('suppliers')
    op.drop_table('stock_categories')
    op.drop_table('room_charges')
    op.drop_table('pos_settings')
    op.drop_table('pos_counters')
    op.drop_table('pay_settings')
    op.drop_table('pay_profiles')
    op.drop_table('pay_components')
    op.drop_table('dining_tables')
