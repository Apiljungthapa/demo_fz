"""Alerts for the people who look after rooms: a guest has just booked on the website.

Every screen asks "what is new since the last booking I saw?" every few seconds, so each person who may handle rooms
(Rooms, Front desk or Bookings ticked) is told, on whatever screen they are on, without anything being stored per person.
"""
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import DB, permitted
from app.models import Booking, BookingStatus

# Whoever has one of these parts ticked is told about a new website booking.
RoomsAdmin = permitted("rooms", "frontdesk", "bookings")

router = APIRouter(prefix="/alerts", tags=["admin: alerts"])


class NewBooking(BaseModel):
    id: int
    reference: str
    guest_name: str
    room_name: str
    check_in: str
    check_out: str
    nights: int
    guests: int
    total_amount: float
    created_at: str


class BookingAlerts(BaseModel):
    pending: int  # website bookings still waiting for a yes or no
    latest_id: int  # the newest website booking (0 when there is none)
    new: list[NewBooking]  # website bookings newer than `after_id`, newest first (at most 10)
    new_count: int


@router.get("/bookings", response_model=BookingAlerts)
async def booking_alerts(admin: RoomsAdmin, db: DB, after_id: Annotated[int | None, Query(ge=0)] = None):
    """`after_id` is the newest booking this screen has already seen. Leave it out to just learn the current state."""
    website = Booking.source == "website"
    pending = await db.scalar(select(func.count()).select_from(Booking).where(website, Booking.status == BookingStatus.pending.value)) or 0
    latest = await db.scalar(select(func.coalesce(func.max(Booking.id), 0)).where(website)) or 0
    rows, count = [], 0
    if after_id is not None and latest > after_id:
        count = await db.scalar(select(func.count()).select_from(Booking).where(website, Booking.id > after_id)) or 0
        rows = (await db.scalars(select(Booking).where(website, Booking.id > after_id).order_by(Booking.id.desc()).limit(10))).all()
    return BookingAlerts(
        pending=pending, latest_id=latest, new_count=count,
        new=[NewBooking(id=b.id, reference=b.reference, guest_name=b.guest_name, room_name=b.room.name, check_in=b.check_in.isoformat(),
                        check_out=b.check_out.isoformat(), nights=b.nights, guests=b.guests, total_amount=float(b.total_amount),
                        created_at=b.created_at.isoformat()) for b in rows],
    )
