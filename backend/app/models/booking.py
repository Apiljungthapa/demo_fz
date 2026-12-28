from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import JSONType, TimestampMixin, UTCDateTime
from app.models.room import Room


class BookingStatus(StrEnum):
    pending = "pending"
    confirmed = "confirmed"
    checked_in = "checked_in"
    checked_out = "checked_out"
    cancelled = "cancelled"
    # The guest never came. The room is given back for other guests; the booking stays on record.
    no_show = "no_show"


# Bookings that are still waiting for the guest to arrive (a numbered room can be given to them in advance).
UPCOMING_STATUSES = (BookingStatus.pending.value, BookingStatus.confirmed.value)
# Bookings in these states hold a room.
ACTIVE_STATUSES = (BookingStatus.pending.value, BookingStatus.confirmed.value, BookingStatus.checked_in.value)
# Bookings in these states count as revenue on the dashboard.
REVENUE_STATUSES = (BookingStatus.confirmed.value, BookingStatus.checked_in.value, BookingStatus.checked_out.value)

GUEST_TITLES = ("Mr", "Mrs", "Ms", "Miss", "Dr", "Mx")

# Where a booking came from. The website makes "website"; the front desk enters the others by hand.
BOOKING_SOURCES = {
    "website": "Website",
    "phone": "Phone call",
    "walk_in": "Walk-in (booked at the desk)",
    "email": "Email / message",
    "agent": "Travel agent / company",
    "other": "Other",
}


class Booking(TimestampMixin, Base):
    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint("check_out > check_in", name="dates_ordered"),
        CheckConstraint("guests >= 1", name="guests_positive"),
        CheckConstraint("nights >= 1", name="nights_positive"),
        CheckConstraint("total_amount >= 0", name="total_not_negative"),
        CheckConstraint(f"status IN ({', '.join(repr(s.value) for s in BookingStatus)})", name="status_valid"),
        Index("ix_bookings_room_dates", "room_id", "check_in", "check_out"),
        Index("ix_bookings_status", "status"),
        Index("ix_bookings_created_at", "created_at"),
        Index("ix_bookings_email", "email"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(12), unique=True, nullable=False)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="RESTRICT"), nullable=False)
    check_in: Mapped[date] = mapped_column(Date, nullable=False)
    check_out: Mapped[date] = mapped_column(Date, nullable=False)
    nights: Mapped[int] = mapped_column(Integer, nullable=False)
    guests: Mapped[int] = mapped_column(Integer, nullable=False)

    title: Mapped[str] = mapped_column(String(10), nullable=False)
    first_name: Mapped[str] = mapped_column(String(80), nullable=False)
    last_name: Mapped[str] = mapped_column(String(80), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    special_requests: Mapped[str] = mapped_column(Text, nullable=False, default="")

    total_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    # Price per night at the moment of booking: [{"date": "2026-01-01", "price": "2500.00"}, ...]
    price_breakdown: Mapped[list[dict]] = mapped_column(JSONType, nullable=False, default=list)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default=BookingStatus.pending.value)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="website")
    admin_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")

    # How the guest pays: always "reception" (at the hotel). Online payment was removed.
    payment_method: Mapped[str] = mapped_column(String(20), nullable=False, default="reception", server_default="reception")
    payment_status: Mapped[str] = mapped_column(String(20), nullable=False, default="unpaid", server_default="unpaid")
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    # The numbered room (see RoomUnit): given in advance by the desk (a reserved room) or at check-in at the latest.
    unit_id: Mapped[int | None] = mapped_column(ForeignKey("room_units.id", ondelete="SET NULL"), nullable=True)
    # When the guest said they would arrive ("18:30"), or "" when they did not say.
    arrival_time: Mapped[str] = mapped_column(String(5), nullable=False, default="", server_default="")
    # A leaving time agreed with the guest ("15:00" for a late check-out), or "" for the hotel's usual check-out time.
    departure_time: Mapped[str] = mapped_column(String(5), nullable=False, default="", server_default="")
    # Why it was cancelled or marked as a no-show, as typed by the desk.
    status_note: Mapped[str] = mapped_column(String(200), nullable=False, default="", server_default="")
    # The staff member who entered a booking by hand (empty for website bookings).
    created_by: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True)

    room: Mapped[Room] = relationship(lazy="joined", innerjoin=True)
    unit: Mapped["RoomUnit | None"] = relationship("RoomUnit", lazy="joined", foreign_keys=[unit_id])  # noqa: F821

    @property
    def unit_number(self) -> str | None:
        return self.unit.number if self.unit else None

    @property
    def guest_name(self) -> str:
        return f"{self.title} {self.first_name} {self.last_name}".strip()
