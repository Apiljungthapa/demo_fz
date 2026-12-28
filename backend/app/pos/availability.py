"""Room availability for the front desk, checked the same way the website checks it.

A room kind (`rooms` row) has `quantity` numbered rooms. On each night, bookings that hold a room plus walk-in guests
(stays without a booking) must stay below that number. The kind's row is locked while a walk-in is checked in or a
numbered room is removed, so a booking made on the website at the same moment cannot take the last room too.
"""
from collections import defaultdict
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import ACTIVE_STATUSES, Booking, Room, RoomUnit, Stay
from app.services.stay import in_house_nights, in_house_query, local_now


def _nights(start: date, end: date):
    return (start + timedelta(days=i) for i in range(max((end - start).days, 0)))


def lock_kind(db: Session, room_type_id: int) -> Room:
    kind = db.execute(select(Room).where(Room.id == room_type_id).with_for_update()).unique().scalar_one_or_none()
    if kind is None:
        raise HTTPException(404, "Room type not found")
    return kind


def taken_by_night(db: Session, room_type_id: int, start: date, end: date, *, skip_stay_id: int | None = None,
                   skip_booking_id: int | None = None) -> dict[date, int]:
    taken: dict[date, int] = defaultdict(int)
    q = select(Booking.check_in, Booking.check_out).where(
        Booking.room_id == room_type_id, Booking.status.in_(ACTIVE_STATUSES), Booking.check_in < end, Booking.check_out > start)
    if skip_booking_id:
        q = q.where(Booking.id != skip_booking_id)
    for b_in, b_out in db.execute(q):
        for night in _nights(max(b_in, start), min(b_out, end)):
            taken[night] += 1
    # guests in the house: walk-ins, and anyone still in the room past their leaving time (they hold it tonight too)
    moment = local_now()
    q = in_house_query(start, end, moment).where(RoomUnit.room_type_id == room_type_id)
    if skip_stay_id:
        q = q.where(Stay.id != skip_stay_id)
    if skip_booking_id:
        q = q.where(or_(Stay.booking_id.is_(None), Stay.booking_id != skip_booking_id))
    for row in db.execute(q):
        for night in in_house_nights(row, start, end, moment):
            taken[night] += 1
    return taken


def taken_by_type(db: Session, start: date, end: date) -> dict[int, dict[date, int]]:
    """taken_by_night for every room type at once, in two queries (the room board shows all types together)."""
    out: dict[int, dict[date, int]] = defaultdict(lambda: defaultdict(int))
    q = select(Booking.room_id, Booking.check_in, Booking.check_out).where(
        Booking.status.in_(ACTIVE_STATUSES), Booking.check_in < end, Booking.check_out > start)
    for kind, b_in, b_out in db.execute(q):
        for night in _nights(max(b_in, start), min(b_out, end)):
            out[kind][night] += 1
    moment = local_now()
    for row in db.execute(in_house_query(start, end, moment)):
        for night in in_house_nights(row, start, end, moment):
            out[row[0]][night] += 1
    return out


def ensure_walk_in_fits(db: Session, room_type_id: int, start: date, end: date, *, skip_stay_id: int | None = None) -> None:
    """Refuse a walk-in (or a longer stay) that would take a room already promised to a booked guest."""
    kind = lock_kind(db, room_type_id)
    taken = taken_by_night(db, room_type_id, start, end, skip_stay_id=skip_stay_id)
    full = sorted(n for n, c in taken.items() if c >= kind.quantity)
    if full:
        raise HTTPException(409, f"All {kind.name} rooms are booked on {full[0].isoformat()}. Choose another room type or fewer nights.")


def sync_quantity(db: Session, room_type_id: int) -> None:
    """The website sells as many rooms of a kind as there are numbered rooms of that kind."""
    units = db.query(RoomUnit).filter(RoomUnit.room_type_id == room_type_id).count()
    kind = lock_kind(db, room_type_id)
    if units:
        kind.quantity = min(max(units, 1), 500)
