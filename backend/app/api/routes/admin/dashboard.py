from datetime import timedelta
from typing import Literal

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import DB, permitted
from app.api.routes.admin.bookings import to_admin
from app.core.config import settings
from app.models import Booking, BookingStatus
from app.schemas.dashboard import Charts, Summary
from app.services import dashboard as stats

DashboardAdmin = permitted("dashboard")

router = APIRouter(prefix="/dashboard", tags=["admin: dashboard"])


async def _count(db: DB, *conditions) -> int:
    return await db.scalar(select(func.count()).select_from(Booking).where(*conditions)) or 0


@router.get("/summary", response_model=Summary)
async def summary(admin: DashboardAdmin, db: DB):
    today = settings.today()
    this_month = stats.month_start(today)
    next_month = stats.month_start(today, 1)
    last_month = stats.month_start(today, -1)

    occupancy, units = await stats.occupancy_by_day(db, today, 30)
    occupancy_avg = round(sum(v for _, v in occupancy) / len(occupancy), 1) if occupancy else 0.0

    upcoming = (await db.scalars(
        select(Booking)
        .where(
            Booking.status.in_((BookingStatus.pending.value, BookingStatus.confirmed.value)),
            Booking.check_in >= today,
            Booking.check_in <= today + timedelta(days=7),
        )
        .order_by(Booking.check_in, Booking.id)
        .limit(8)
    )).all()
    recent = (await db.scalars(select(Booking).order_by(Booking.created_at.desc(), Booking.id.desc()).limit(8))).all()

    return Summary(
        today=today,
        arrivals_today=await _count(
            db, Booking.check_in == today,
            Booking.status.in_((BookingStatus.pending.value, BookingStatus.confirmed.value)),
        ),
        departures_today=await _count(
            db, Booking.check_out == today,
            Booking.status.in_((BookingStatus.confirmed.value, BookingStatus.checked_in.value)),
        ),
        in_house=await _count(db, Booking.status == BookingStatus.checked_in.value),
        pending=await _count(db, Booking.status == BookingStatus.pending.value),
        bookings_this_month=await stats.count_created(db, this_month, next_month),
        bookings_last_month=await stats.count_created(db, last_month, this_month),
        revenue_this_month=await stats.revenue_between(db, this_month, next_month),
        revenue_last_month=await stats.revenue_between(db, last_month, this_month),
        occupancy_next_30=occupancy_avg,
        rooms_total=units,
        upcoming_arrivals=[to_admin(b) for b in upcoming],
        recent_bookings=[to_admin(b) for b in recent],
    )


@router.get("/charts", response_model=Charts)
async def charts(admin: DashboardAdmin, db: DB, range: Literal["30d", "12m"] = "30d"):  # noqa: A002
    return await stats.charts(db, range)
