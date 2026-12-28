"""Initial schema: rooms, room photos, seasonal prices, bookings, gallery, admins.

Written for MySQL 8 (InnoDB, utf8mb4). Times are stored as UTC in DATETIME(6) columns.

Revision ID: 0001
Revises: 
Create Date: 2026-12-19
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = '0001'
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# UTC moments: DATETIME(6) on MySQL (see app/models/mixins.py, UTCDateTime).
UTC_DATETIME = sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")
JSON = sa.JSON()
# Every table: InnoDB (transactions, foreign keys, row locks) and full Unicode.
TABLE = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"}


def upgrade() -> None:
    op.create_table('admin_users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('full_name', sa.String(length=120), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
    sa.Column('last_login_at', UTC_DATETIME, nullable=True),
    sa.Column('password_changed_at', UTC_DATETIME, nullable=True),
    sa.Column('created_at', UTC_DATETIME, nullable=False),
    sa.Column('updated_at', UTC_DATETIME, nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_admin_users')),
    sa.UniqueConstraint('email', name=op.f('uq_admin_users_email')),
    **TABLE
    )
    op.create_table('gallery_photos',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('file_path', sa.String(length=255), nullable=False),
    sa.Column('thumb_path', sa.String(length=255), nullable=False),
    sa.Column('caption', sa.String(length=120), nullable=False),
    sa.Column('category', sa.String(length=20), nullable=False),
    sa.Column('width', sa.Integer(), nullable=False),
    sa.Column('height', sa.Integer(), nullable=False),
    sa.Column('sort_order', sa.Integer(), nullable=False),
    sa.Column('created_at', UTC_DATETIME, nullable=False),
    sa.CheckConstraint("category IN ('hotel', 'restaurant', 'rooms')", name=op.f('ck_gallery_photos_category_valid')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_gallery_photos')),
    **TABLE
    )
    op.create_table('rooms',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('slug', sa.String(length=100), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('summary', sa.String(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('price_per_night', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('capacity', sa.Integer(), nullable=False),
    sa.Column('beds', sa.String(length=120), nullable=False),
    sa.Column('size_sqm', sa.Integer(), nullable=True),
    sa.Column('amenities', JSON, nullable=False),
    sa.Column('quantity', sa.Integer(), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
    sa.Column('sort_order', sa.Integer(), server_default='0', nullable=False),
    sa.Column('created_at', UTC_DATETIME, nullable=False),
    sa.Column('updated_at', UTC_DATETIME, nullable=False),
    sa.CheckConstraint("kind IN ('single', 'double', 'twin', 'family', 'suite', 'other')", name=op.f('ck_rooms_kind_valid')),
    sa.CheckConstraint('capacity >= 1 AND capacity <= 20', name=op.f('ck_rooms_capacity_range')),
    sa.CheckConstraint('price_per_night >= 0', name=op.f('ck_rooms_price_not_negative')),
    sa.CheckConstraint('quantity >= 1 AND quantity <= 500', name=op.f('ck_rooms_quantity_range')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_rooms')),
    sa.UniqueConstraint('name', name=op.f('uq_rooms_name')),
    sa.UniqueConstraint('slug', name=op.f('uq_rooms_slug')),
    **TABLE
    )
    op.create_table('bookings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('reference', sa.String(length=12), nullable=False),
    sa.Column('room_id', sa.Integer(), nullable=False),
    sa.Column('check_in', sa.Date(), nullable=False),
    sa.Column('check_out', sa.Date(), nullable=False),
    sa.Column('nights', sa.Integer(), nullable=False),
    sa.Column('guests', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=10), nullable=False),
    sa.Column('first_name', sa.String(length=80), nullable=False),
    sa.Column('last_name', sa.String(length=80), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('phone', sa.String(length=32), nullable=False),
    sa.Column('special_requests', sa.Text(), nullable=False),
    sa.Column('total_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('price_breakdown', JSON, nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('admin_notes', sa.Text(), nullable=False),
    sa.Column('created_at', UTC_DATETIME, nullable=False),
    sa.Column('updated_at', UTC_DATETIME, nullable=False),
    sa.CheckConstraint("status IN ('pending', 'confirmed', 'checked_in', 'checked_out', 'cancelled')", name=op.f('ck_bookings_status_valid')),
    sa.CheckConstraint('check_out > check_in', name=op.f('ck_bookings_dates_ordered')),
    sa.CheckConstraint('guests >= 1', name=op.f('ck_bookings_guests_positive')),
    sa.CheckConstraint('nights >= 1', name=op.f('ck_bookings_nights_positive')),
    sa.CheckConstraint('total_amount >= 0', name=op.f('ck_bookings_total_not_negative')),
    sa.ForeignKeyConstraint(['room_id'], ['rooms.id'], name=op.f('fk_bookings_room_id_rooms'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_bookings')),
    sa.UniqueConstraint('reference', name=op.f('uq_bookings_reference')),
    **TABLE
    )
    op.create_index('ix_bookings_created_at', 'bookings', ['created_at'], unique=False)
    op.create_index('ix_bookings_email', 'bookings', ['email'], unique=False)
    op.create_index('ix_bookings_room_dates', 'bookings', ['room_id', 'check_in', 'check_out'], unique=False)
    op.create_index('ix_bookings_status', 'bookings', ['status'], unique=False)

    op.create_table('room_images',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('room_id', sa.Integer(), nullable=False),
    sa.Column('file_path', sa.String(length=255), nullable=False),
    sa.Column('thumb_path', sa.String(length=255), nullable=False),
    sa.Column('alt_text', sa.String(length=160), nullable=False),
    sa.Column('width', sa.Integer(), nullable=False),
    sa.Column('height', sa.Integer(), nullable=False),
    sa.Column('sort_order', sa.Integer(), nullable=False),
    sa.Column('created_at', UTC_DATETIME, nullable=False),
    sa.ForeignKeyConstraint(['room_id'], ['rooms.id'], name=op.f('fk_room_images_room_id_rooms'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_room_images')),
    **TABLE
    )
    op.create_index('ix_room_images_room_sort', 'room_images', ['room_id', 'sort_order'], unique=False)

    op.create_table('seasonal_rates',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('room_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('start_date', sa.Date(), nullable=False),
    sa.Column('end_date', sa.Date(), nullable=False),
    sa.Column('price_per_night', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('created_at', UTC_DATETIME, nullable=False),
    sa.Column('updated_at', UTC_DATETIME, nullable=False),
    sa.CheckConstraint('end_date >= start_date', name=op.f('ck_seasonal_rates_dates_ordered')),
    sa.CheckConstraint('price_per_night >= 0', name=op.f('ck_seasonal_rates_price_not_negative')),
    sa.ForeignKeyConstraint(['room_id'], ['rooms.id'], name=op.f('fk_seasonal_rates_room_id_rooms'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_seasonal_rates')),
    **TABLE
    )
    op.create_index('ix_seasonal_rates_room_dates', 'seasonal_rates', ['room_id', 'start_date', 'end_date'], unique=False)



def downgrade() -> None:
    # Dropping a table drops its indexes too. (MySQL refuses to drop an index on its own
    # while a foreign key uses it.) Children first, because of the foreign keys.
    op.drop_table('seasonal_rates')
    op.drop_table('room_images')
    op.drop_table('bookings')
    op.drop_table('rooms')
    op.drop_table('gallery_photos')
    op.drop_table('admin_users')
