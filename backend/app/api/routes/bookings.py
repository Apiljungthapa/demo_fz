import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import EmailStr
from sqlalchemy import func, select

from app.api.deps import DB
from app.core.ratelimit import booking_limiter, lookup_limiter
from app.models import Booking, PosSetting
from app.schemas.booking import BookingCreate, BookingPublic
from app.services import audit
from app.services.bookings import create_booking

log = logging.getLogger(__name__)

router = APIRouter(prefix="/bookings", tags=["bookings"])


@router.post(
    "",
    response_model=BookingPublic,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(booking_limiter)],
)
async def make_booking(data: BookingCreate, request: Request, db: DB):
    """A guest books a room from the website. The booking starts as pending until the hotel confirms it."""
    if data.website:
        log.info("Booking rejected by honeypot")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Your booking could not be sent.")
    booking = await create_booking(db, data)
    log.info("New booking %s for room %s", booking.reference, booking.room_id)
    await audit.record(
        db, action="booking.created", summary=f"New booking {booking.reference} from the website", role="guest",
        email=booking.email, name=booking.guest_name, target_type="booking", target_id=str(booking.id), ip=audit.client_ip(request),
    )
    return booking


@router.get("/policy")
async def booking_policy(db: DB):
    """The hotel's check-in and check-out times, shown on the booking form (set by the owner under Settings)."""
    rows = dict((await db.execute(
        select(PosSetting.key, PosSetting.value).where(PosSetting.key.in_(("checkin_time", "checkout_time")))
    )).all())
    return {"checkin_time": rows.get("checkin_time") or "14:00", "checkout_time": rows.get("checkout_time") or "12:00"}


@router.get("/lookup", response_model=BookingPublic, dependencies=[Depends(lookup_limiter)])
async def lookup_booking(
    db: DB,
    reference: Annotated[str, Query(min_length=4, max_length=12)],
    email: EmailStr,
):
    """Find a booking by its reference and the email it was made with."""
    booking = (await db.scalars(
        select(Booking).where(
            Booking.reference == reference.strip().upper(),
            func.lower(Booking.email) == email.lower(),
        )
    )).one_or_none()
    if booking is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="We could not find a booking with that reference and email.")
    return booking
