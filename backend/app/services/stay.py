"""Availability and pricing for a stay.

A stay covers the nights from check-in up to, but not including, check-out.
A room kind has `quantity` physical rooms. It is available when, on every night
of the stay, fewer than `quantity` bookings that hold a room overlap that night.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import ACTIVE_STATUSES, Booking, Room, RoomUnit, SeasonalRate, Stay
from app.services.nepali import bs_day_label

# How far after the asked dates the website looks for the next free stay of the same length.
LOOK_AHEAD_DAYS = 120


def stay_nights(check_in: date, check_out: date) -> list[date]:
    return [check_in + timedelta(days=i) for i in range((check_out - check_in).days)]


# ------------------------------------------------------------------ guests in the house
def local_now() -> datetime:
    """The hotel's clock, without a time zone: stays are stored in the hotel's local time."""
    return settings.now().replace(tzinfo=None)


def held_until(expected_checkout: datetime, moment: datetime | None = None) -> date:
    """The day a guest in the house gives their room back (they hold every night before it). A guest past their
    leaving time who is still in the room holds it tonight as well, until the desk checks them out or extends the
    stay, so the room is not sold or given to someone else while they are in it."""
    moment = moment or local_now()
    if expected_checkout < moment:
        return max(expected_checkout.date(), moment.date() + timedelta(days=1))
    return expected_checkout.date()


def in_house_query(start: date, end: date, moment: datetime) -> Select:
    """Guests in the house who may hold a room on the nights start..end: (room type, stay id, booking id, checked in,
    leaving time, the booking's check-out). Those past their leaving time are included whatever the dates."""
    return (
        select(RoomUnit.room_type_id, Stay.id, Stay.booking_id, Stay.checkin_at, Stay.expected_checkout, Booking.check_out)
        .join(RoomUnit, RoomUnit.id == Stay.room_id)
        .outerjoin(Booking, Booking.id == Stay.booking_id)
        .where(Stay.status == "in", Stay.checkin_at < datetime.combine(end, time.min),
               or_(Stay.expected_checkout > datetime.combine(start, time.min), Stay.expected_checkout < moment))
    )


def in_house_nights(row, start: date, end: date, moment: datetime) -> list[date]:
    """The nights start..end that a guest in the house holds on top of what their booking already counts: the whole
    stay of a walk-in, and for a booked guest past their leaving time the nights after the booking's check-out."""
    _kind, _stay_id, booking_id, checkin_at, expected_checkout, booking_out = row
    first = booking_out if booking_id is not None and booking_out is not None else checkin_at.date()
    return stay_nights(max(first, start), min(held_until(expected_checkout, moment), end))


def stay_problem(check_in: date, check_out: date, today: date | None = None) -> str | None:
    """Return a message for the guest when the dates cannot be booked, else None."""
    today = today or settings.today()
    if check_in < today:
        return "Check-in cannot be in the past."
    if check_out <= check_in:
        return "Check-out must be at least one day after check-in."
    nights = (check_out - check_in).days
    if nights > settings.max_stay_nights:
        return f"Stays can be at most {settings.max_stay_nights} nights. Please contact us for longer stays."
    if check_in > today + timedelta(days=settings.booking_window_days):
        return f"Bookings open {settings.booking_window_days} days ahead. Please choose an earlier date."
    return None


def require_valid_stay(check_in: date, check_out: date) -> None:
    problem = stay_problem(check_in, check_out)
    if problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=problem)


async def booked_by_night(
    db: AsyncSession, room_ids: list[int], check_in: date, check_out: date, exclude_booking_id: int | None = None
) -> dict[int, dict[date, int]]:
    """For each room, how many rooms are taken on each night of the stay."""
    if not room_ids:
        return {}
    query = select(Booking.room_id, Booking.check_in, Booking.check_out).where(
        Booking.room_id.in_(room_ids),
        Booking.status.in_(ACTIVE_STATUSES),
        Booking.check_in < check_out,
        Booking.check_out > check_in,
    )
    if exclude_booking_id is not None:
        query = query.where(Booking.id != exclude_booking_id)

    taken: dict[int, dict[date, int]] = defaultdict(lambda: defaultdict(int))
    for room_id, b_in, b_out in await db.execute(query):
        start, end = max(b_in, check_in), min(b_out, check_out)
        for night in stay_nights(start, end):
            taken[room_id][night] += 1

    # Guests in the house hold a room too: walk-ins (no booking), and anyone still in the room past their leaving time.
    moment = local_now()
    in_house = in_house_query(check_in, check_out, moment).where(RoomUnit.room_type_id.in_(room_ids))
    if exclude_booking_id is not None:
        in_house = in_house.where(or_(Stay.booking_id.is_(None), Stay.booking_id != exclude_booking_id))
    for row in await db.execute(in_house):
        for night in in_house_nights(row, check_in, check_out, moment):
            taken[row[0]][night] += 1
    return taken


def units_left(room: Room, taken: dict[date, int]) -> int:
    return max(0, room.quantity - max(taken.values(), default=0))


async def priced_nights(
    db: AsyncSession, rooms: list[Room], check_in: date, check_out: date
) -> dict[int, list[tuple[date, Decimal, str | None]]]:
    """Each night of the stay for each room: its price, and the name of the seasonal price that sets it (None = base price)."""
    last_night = check_out - timedelta(days=1)
    rates = (await db.scalars(
        select(SeasonalRate).where(
            SeasonalRate.room_id.in_([r.id for r in rooms]),
            SeasonalRate.start_date <= last_night,
            SeasonalRate.end_date >= check_in,
        )
    )).all()
    by_room: dict[int, list[SeasonalRate]] = defaultdict(list)
    for rate in rates:
        by_room[rate.room_id].append(rate)
    return {room.id: price_nights(room, by_room[room.id], check_in, check_out) for room in rooms}


def price_nights(room: Room, rates: list[SeasonalRate], check_in: date, check_out: date) -> list[tuple[date, Decimal, str | None]]:
    """Each night with its price and the seasonal price that sets it (None = base price). The latest-starting seasonal
    price wins where two overlap. Shared by the website and the front desk, so both always quote the same."""
    newest_first = sorted(rates, key=lambda r: r.start_date, reverse=True)
    nights = []
    for night in stay_nights(check_in, check_out):
        rate = next((r for r in newest_first if r.start_date <= night <= r.end_date), None)
        nights.append((night, Decimal(rate.price_per_night if rate else room.price_per_night), rate.name if rate else None))
    return nights


async def nightly_prices(
    db: AsyncSession, rooms: list[Room], check_in: date, check_out: date
) -> dict[int, list[tuple[date, Decimal]]]:
    """Price of each night for each room: a seasonal price when one covers the night, else the base price."""
    priced = await priced_nights(db, rooms, check_in, check_out)
    return {room_id: [(d, p) for d, p, _ in nights] for room_id, nights in priced.items()}


@dataclass
class FreeAgain:
    """A sold-out stay: the nights with no room left, and the first stay of the same length that is free."""
    full_nights: list[date]
    next_check_in: date | None = None
    next_check_out: date | None = None

    def message(self) -> str:
        days = ", ".join(_day(d) for d in self.full_nights[:4]) + (" …" if len(self.full_nights) > 4 else "")
        text = f"Sorry, this room is fully booked on {days}."
        if self.next_check_in and self.next_check_out:
            nights = (self.next_check_out - self.next_check_in).days
            text += (f" It is free again from {_day(self.next_check_in)} for {nights} night{'s' if nights != 1 else ''},"
                     f" until {_day(self.next_check_out)}.")
        else:
            text += " Try other dates or another room."
        return text


def _day(d: date) -> str:
    """"24 Dec (९ पौष)": both calendars, for guests from Nepal and from abroad."""
    return f"{d.day} {d.strftime('%b')} ({bs_day_label(d)})"


async def free_again(db: AsyncSession, rooms: list[Room], check_in: date, check_out: date) -> dict[int, FreeAgain]:
    """For each room: the asked nights that are sold out, and the first stay of as many nights, starting after the asked
    check-in and within the booking window, on which every night still has a room. One look at the bookings for all."""
    nights = (check_out - check_in).days
    last_start = min(check_in + timedelta(days=LOOK_AHEAD_DAYS), settings.today() + timedelta(days=settings.booking_window_days))
    taken = await booked_by_night(db, [r.id for r in rooms], check_in, last_start + timedelta(days=nights))
    out = {}
    for room in rooms:
        t = taken.get(room.id, {})
        full = {d for d, n in t.items() if n >= room.quantity}
        found = None
        start = check_in + timedelta(days=1)
        while start <= last_start:
            # the last full night inside this window, if any: the next window that can work starts the day after it
            blocked = next((start + timedelta(days=i) for i in range(nights - 1, -1, -1) if start + timedelta(days=i) in full), None)
            if blocked is None:
                found = start
                break
            start = blocked + timedelta(days=1)
        out[room.id] = FreeAgain(
            full_nights=[d for d in stay_nights(check_in, check_out) if d in full],
            next_check_in=found, next_check_out=found + timedelta(days=nights) if found else None,
        )
    return out


@dataclass
class StayQuote:
    nights: list[tuple[date, Decimal]]
    total: Decimal
    units_left: int
    # night -> name of the seasonal price that applies (nights at the base price are not listed)
    offers: dict[date, str] = field(default_factory=dict)
    # what the same nights cost at the base price
    regular_total: Decimal = Decimal("0")

    @property
    def available(self) -> bool:
        return self.units_left > 0

    @property
    def average(self) -> Decimal:
        if not self.nights:
            return Decimal("0")
        return (self.total / len(self.nights)).quantize(Decimal("0.01"))


async def quote_rooms(db: AsyncSession, rooms: list[Room], check_in: date, check_out: date) -> dict[int, StayQuote]:
    taken = await booked_by_night(db, [r.id for r in rooms], check_in, check_out)
    priced = await priced_nights(db, rooms, check_in, check_out)
    quotes = {}
    for room in rooms:
        nights = [(d, p) for d, p, _ in priced[room.id]]
        quotes[room.id] = StayQuote(
            nights=nights,
            total=sum((p for _, p in nights), Decimal("0")),
            units_left=units_left(room, taken.get(room.id, {})),
            offers={d: name for d, _, name in priced[room.id] if name},
            regular_total=Decimal(room.price_per_night) * len(nights),
        )
    return quotes
