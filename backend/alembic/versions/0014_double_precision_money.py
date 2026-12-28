"""money, stock and payroll numbers: DOUBLE instead of FLOAT

MySQL's FLOAT keeps only about 7 digits and returns 6, so a bill of 23757.85 came back as 23757.8.
SQLite always stores 8-byte numbers, so nothing changes there.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-24 15:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0014'
down_revision: str | None = '0013'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = {
    'folio_items': ['price', 'qty'],
    'inv_items': ['cost', 'reorder_level', 'stock'],
    'order_items': ['price'],
    'orders': ['discount', 'service_charge', 'subtotal', 'total', 'vat'],
    'pay_amounts': ['amount'],
    'pay_attendance': ['hours'],
    'pay_employees': ['monthly_salary', 'required_daily_hours'],
    'pay_params': ['value'],
    'pay_run_lines': ['employee_pf', 'gross', 'net', 'tax'],
    'pay_salary_history': ['monthly_salary', 'required_daily_hours'],
    'pay_slabs': ['rate', 'width'],
    'pos_payments': ['amount'],
    'purchase_lines': ['qty', 'unit_cost'],
    'purchases': ['paid', 'total'],
    'recipes': ['qty'],
    'room_charges': ['price'],
    'stays': ['discount', 'grand_total', 'rate', 'room_total', 'service_charge', 'subtotal', 'vat'],
    'stock_moves': ['qty', 'unit_cost'],
}
NULLABLE = {('pay_slabs', 'width')}


def change(old: sa.types.TypeEngine, new: sa.types.TypeEngine) -> None:
    if op.get_bind().dialect.name == 'sqlite':
        return
    for table, columns in COLUMNS.items():
        for column in columns:
            op.alter_column(table, column, existing_type=old, type_=new, existing_nullable=(table, column) in NULLABLE)


def upgrade() -> None:
    change(sa.Float(), sa.Double())


def downgrade() -> None:
    change(sa.Double(), sa.Float())
