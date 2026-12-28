import secrets
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import ACTIVE_STATUSES, Booking, BookingStatus, Room
from app.schemas.booking import BookingCreate
from app.services.stay import booked_by_night, free_again, nightly_prices, require_valid_stay, units_left

# No 0/O, 1/I/L: references are read out over the phone.
REFERENCE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

# Which status an admin can move a booking to from each status.
TRANSITIONS: dict[str, tuple[str, ...]] = {
    # Check-in and check-out are done on the Front desk screen (they give the guest a numbered room and a bill).
    BookingStatus.pending: (BookingStatus.confirmed, BookingStatus.cancelled),
    BookingStatus.confirmed: (BookingStatus.cancelled, BookingStatus.pending, BookingStatus.no_show),
    BookingStatus.checked_in: (),
    BookingStatus.checked_out: (),
    # Reopening gives a booking that has lost its room: it waits again until a room number is kept and it is confirmed.
    BookingStatus.cancelled: (BookingStatus.pending,),
    # The guest turned up after all (late, or the desk pressed it by mistake).
    BookingStatus.no_show: (BookingStatus.pending, BookingStatus.cancelled),
}

# A booking is confirmed only with a numbered room kept for the guest, so every confirmed guest has a room waiting.
NEEDS_ROOM = "Choose a room number for this guest first (“Keep for this guest”), then confirm the booking."


def allowed_statuses(current: str, check_in: date | None = None, today: date | None = None) -> list[str]:
    """`check_in` given: "no-show" is only offered once the arrival day has come."""
    today = today or settings.today()
    return [str(s) for s in TRANSITIONS.get(current, ())
            if not (s == BookingStatus.no_show and check_in is not None and check_in > today)]


def status_problem(booking: Booking, new_status: str, today: date | None = None) -> str | None:
    """Why the booking cannot move to `new_status`, or None. The same rule for the admin panel and the front desk."""
    if new_status not in allowed_statuses(booking.status):
        return f"A {booking.status.replace('_', ' ')} booking cannot be changed to {new_status.replace('_', ' ')}."
    if new_status == BookingStatus.no_show and booking.check_in > (today or settings.today()):
        return "A guest can only be marked as a no-show on or after the arrival day."
    if new_status == BookingStatus.confirmed and booking.unit_id is None:
        return NEEDS_ROOM
    return None


def apply_status(booking: Booking, new_status: str, note: str | None = None) -> None:
    """Change the status. A cancelled or no-show booking gives its reserved room back (the log keeps which room it was)."""
    booking.status = new_status
    if new_status not in ACTIVE_STATUSES:
        booking.unit_id = None
    if note is not None:
        booking.status_note = note.strip()[:200]


def new_reference() -> str:
    return "FP" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(6))


async def lock_room(db: AsyncSession, room_id: int, active_only: bool = True) -> Room:
    """Load the room and lock its row until commit, so two bookings for the last room cannot both succeed."""
    query = select(Room).where(Room.id == room_id).with_for_update()
    room = (await db.scalars(query)).one_or_none()
    if room is None or (active_only and not room.is_active):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="This room is not available for booking.")
    return room


async def ensure_free(db: AsyncSession, room: Room, booking: Booking | None, check_in, check_out) -> None:
    taken = await booked_by_night(db, [room.id], check_in, check_out, exclude_booking_id=booking.id if booking else None)
    if units_left(room, taken.get(room.id, {})) < 1:
        detail = "Sorry, this room is fully booked for some of those nights. Please try other dates or another room."
        if booking is None:  # a new booking (often the website, when someone took the last room a moment earlier)
            detail = (await free_again(db, [room], check_in, check_out))[room.id].message()
        raise HTTPException(status.HTTP_409_CONFLICT, detail=detail)


async def create_booking(db: AsyncSession, data: BookingCreate) -> Booking:
    require_valid_stay(data.check_in, data.check_out)
    room = await lock_room(db, data.room_id)
    if data.guests > room.capacity:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"The {room.name} sleeps up to {room.capacity}. Please choose a larger room or book two rooms.",
        )
    await ensure_free(db, room, None, data.check_in, data.check_out)

    nights = (await nightly_prices(db, [room], data.check_in, data.check_out))[room.id]
    total = sum((p for _, p in nights), Decimal("0"))

    for _ in range(5):
        booking = Booking(
            reference=new_reference(),
            room_id=room.id,
            check_in=data.check_in,
            check_out=data.check_out,
            nights=len(nights),
            guests=data.guests,
            title=data.title,
            first_name=data.first_name,
            last_name=data.last_name,
            email=data.email,
            phone=data.phone,
            special_requests=data.special_requests,
            arrival_time=data.arrival_time,
            total_amount=total,
            price_breakdown=[{"date": d.isoformat(), "price": str(p)} for d, p in nights],
            status=BookingStatus.pending.value,
            source="website",
        )
        try:
            async with db.begin_nested():
                db.add(booking)
        except IntegrityError:
            continue  # reference already taken; draw another
        await db.commit()
        await db.refresh(booking)
        return booking
    raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Could not save the booking. Please try again.")


async def change_status(db: AsyncSession, booking: Booking, new_status: str, note: str | None = None) -> None:
    if new_status == booking.status:
        return
    problem = status_problem(booking, new_status)
    if problem:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=problem)
    reopening = booking.status not in ACTIVE_STATUSES and new_status in ACTIVE_STATUSES
    if reopening:
        room = await lock_room(db, booking.room_id, active_only=False)
        await ensure_free(db, room, booking, booking.check_in, booking.check_out)
    apply_status(booking, new_status, note)
