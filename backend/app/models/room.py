from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import JSONType, TimestampMixin, UTCDateTime, utcnow


class RoomKind(StrEnum):
    """Decides which drawing the site shows when a room has no photo yet."""

    single = "single"
    double = "double"
    twin = "twin"
    family = "family"
    suite = "suite"
    other = "other"


class Room(TimestampMixin, Base):
    __tablename__ = "rooms"
    __table_args__ = (
        CheckConstraint("price_per_night >= 0", name="price_not_negative"),
        CheckConstraint("capacity >= 1 AND capacity <= 20", name="capacity_range"),
        CheckConstraint("quantity >= 1 AND quantity <= 500", name="quantity_range"),
        CheckConstraint(f"kind IN ({', '.join(repr(k.value) for k in RoomKind)})", name="kind_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default=RoomKind.other.value)
    summary: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    price_per_night: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    beds: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    size_sqm: Mapped[int | None] = mapped_column(Integer)
    amenities: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    # How many physical rooms of this kind the hotel has; decides availability.
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    # Photos are loaded with the room (one extra query for a whole list of rooms), because
    # an async session cannot fetch them later when a response reads them.
    images: Mapped[list["RoomImage"]] = relationship(
        back_populates="room",
        cascade="all, delete-orphan",
        order_by="(RoomImage.sort_order, RoomImage.id)",
        lazy="selectin",
    )


class RoomImage(Base):
    __tablename__ = "room_images"
    __table_args__ = (Index("ix_room_images_room_sort", "room_id", "sort_order"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    file_path: Mapped[str] = mapped_column(String(255), nullable=False)
    thumb_path: Mapped[str] = mapped_column(String(255), nullable=False)
    alt_text: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)

    room: Mapped[Room] = relationship(back_populates="images")


class SeasonalRate(TimestampMixin, Base):
    """A special nightly price for one room between two dates (both nights included)."""

    __tablename__ = "seasonal_rates"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="dates_ordered"),
        CheckConstraint("price_per_night >= 0", name="price_not_negative"),
        Index("ix_seasonal_rates_room_dates", "room_id", "start_date", "end_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    price_per_night: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    # Deleting a room deletes its seasonal prices in the database (ON DELETE CASCADE).
    room: Mapped[Room] = relationship(lazy="joined", innerjoin=True)

    @property
    def room_name(self) -> str:
        return self.room.name
