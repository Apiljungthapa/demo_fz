"""Numbers for the admin dashboard.

Queries are bounded by date (at most about a year of rows) and grouped in Python,
which keeps them the same on every database and easy to follow.
"""

from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import ACTIVE_STATUSES, REVENUE_STATUSES, Booking, BookingStatus, Room
from app.schemas.dashboard import Charts, NamedValue, SeriesPoint
from app.services.nepali import bs_day_label, bs_month_key, bs_month_label, bs_month_start

STATUS_LABELS = {
    "pending": "Pending",
    "confirmed": "Confirmed",
    "checked_in": "Checked in",
    "checked_out": "Checked out",
    "cancelled": "Cancelled",
    "no_show": "No-show",
}


def local_midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=settings.tz).astimezone(UTC)


def local_date(moment: datetime) -> date:
    if moment.tzinfo is None:  # stored times are UTC
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(settings.tz).date()


def month_start(day: date, shift: int = 0) -> date:
    """First day of the Nepali (Bikram Sambat) month containing `day`, moved by `shift` months."""
    return bs_month_start(day, shift)


async def count_created(db: AsyncSession, start: date, end: date) -> int:
    """Bookings made (not cancelled) on local days start <= day < end."""
    return await db.scalar(
        select(func.count()).where(
            Booking.created_at >= local_midnight(start),
            Booking.created_at < local_midnight(end),
            Booking.status != BookingStatus.cancelled.value,
        )
    ) or 0


async def revenue_between(db: AsyncSession, start: date, end: date) -> Decimal:
    """Value of confirmed stays that check in on start <= day < end."""
    total = await db.scalar(
        select(func.coalesce(func.sum(Booking.total_amount), 0)).where(
            Booking.check_in >= start,
            Booking.check_in < end,
            Booking.status.in_(REVENUE_STATUSES),
        )
    )
    return Decimal(total or 0)


async def occupancy_by_day(db: AsyncSession, start: date, days: int) -> tuple[list[tuple[date, float]], int]:
    """Share of rooms taken on each night from start, and the number of rooms on sale."""
    end = start + timedelta(days=days)
    # MySQL returns SUM() as a Decimal; make it a plain int before mixing it with floats.
    units = int(await db.scalar(select(func.coalesce(func.sum(Room.quantity), 0)).where(Room.is_active.is_(True))) or 0)
    taken: Counter[date] = Counter()
    rows = await db.execute(
        select(Booking.check_in, Booking.check_out)
        .join(Room, Room.id == Booking.room_id)
        .where(
            Booking.status.in_(ACTIVE_STATUSES),
            Booking.check_in < end,
            Booking.check_out > start,
            Room.is_active.is_(True),
        )
    )
    for b_in, b_out in rows:
        night = max(b_in, start)
        while night < min(b_out, end):
            taken[night] += 1
            night += timedelta(days=1)
    result = []
    for i in range(days):
        night = start + timedelta(days=i)
        share = min(100.0, taken[night] * 100 / units) if units else 0.0
        result.append((night, round(share, 1)))
    return result, units


async def charts(db: AsyncSession, range_key: str) -> Charts:
    today = settings.today()
    if range_key == "12m":
        buckets = [month_start(today, -i) for i in range(11, -1, -1)]
        start, end = buckets[0], month_start(today, 1)

        def bucket_of(day: date) -> date:
            return bs_month_start(day)

        def label(day: date) -> str:
            return bs_month_label(day)

        def key(day: date) -> str:
            return bs_month_key(day)
    else:
        range_key = "30d"
        buckets = [today - timedelta(days=i) for i in range(29, -1, -1)]
        start, end = buckets[0], today + timedelta(days=1)

        def bucket_of(day: date) -> date:
            return day

        def label(day: date) -> str:
            return bs_day_label(day)

        def key(day: date) -> str:
            return day.isoformat()

    made = (await db.execute(
        select(Booking.created_at, Booking.status, Booking.room_id).where(
            Booking.created_at >= local_midnight(start), Booking.created_at < local_midnight(end)
        )
    )).all()

    bookings_count: Counter[date] = Counter()
    by_status: Counter[str] = Counter()
    by_room: Counter[int] = Counter()
    for created_at, st, room_id in made:
        by_status[st] += 1
        if st != BookingStatus.cancelled.value:
            bookings_count[bucket_of(local_date(created_at))] += 1
            by_room[room_id] += 1

    revenue: dict[date, Decimal] = defaultdict(Decimal)
    for check_in, total in await db.execute(
        select(Booking.check_in, Booking.total_amount).where(
            Booking.check_in >= start, Booking.check_in < end, Booking.status.in_(REVENUE_STATUSES)
        )
    ):
        revenue[bucket_of(check_in)] += Decimal(total)

    rooms = (await db.execute(select(Room.id, Room.name, Room.is_active).order_by(Room.sort_order, Room.id))).all()
    room_values = [
        NamedValue(key=str(rid), label=name, value=by_room.get(rid, 0))
        for rid, name, active in rooms
        if active or by_room.get(rid)
    ]
    room_values.sort(key=lambda v: -v.value)

    occupancy, _ = await occupancy_by_day(db, today, 30)

    return Charts(
        range=range_key,
        bookings_over_time=[SeriesPoint(key=key(b), label=label(b), value=bookings_count.get(b, 0)) for b in buckets],
        revenue_over_time=[SeriesPoint(key=key(b), label=label(b), value=float(revenue.get(b, 0))) for b in buckets],
        by_room=room_values,
        by_status=[NamedValue(key=s, label=STATUS_LABELS[s], value=by_status.get(s, 0)) for s in STATUS_LABELS],
        occupancy_next_30=[SeriesPoint(key=d.isoformat(), label=bs_day_label(d), value=v) for d, v in occupancy],
    )
