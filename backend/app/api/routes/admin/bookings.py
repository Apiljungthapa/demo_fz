import csv
import io
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import Select, func, or_, select

from app.api.deps import DB, page_params, pages_for, permitted
from app.core.config import settings
from app.models import Booking, BookingStatus
from app.schemas.booking import AdminPaymentUpdate, BookingAdmin, BookingPage, BookingUpdate
from app.services.bookings import allowed_statuses, change_status
from app.services.nepali import bs_date_time_label, bs_label

BookingsAdmin = permitted("bookings")

router = APIRouter(prefix="/bookings", tags=["admin: bookings"])

SortKey = Literal["created_at", "check_in", "check_out", "total_amount", "guest", "reference"]

SORTS = {
    "created_at": Booking.created_at,
    "check_in": Booking.check_in,
    "check_out": Booking.check_out,
    "total_amount": Booking.total_amount,
    "guest": func.lower(Booking.last_name),
    "reference": Booking.reference,
}


def to_admin(booking: Booking) -> BookingAdmin:
    out = BookingAdmin.model_validate(booking)
    out.allowed_statuses = allowed_statuses(booking.status, booking.check_in)
    return out


def _filtered(
    q: str | None,
    room_id: int | None,
    date_field: str,
    date_from: date | None,
    date_to: date | None,
) -> Select:
    query = select(Booking)
    if q and q.strip():
        term = q.strip()
        like = f"%{term}%"
        digits = "".join(ch for ch in term if ch.isdigit())
        conditions = [
            Booking.reference.ilike(like),
            Booking.first_name.ilike(like),
            Booking.last_name.ilike(like),
            Booking.email.ilike(like),
            (Booking.first_name + " " + Booking.last_name).ilike(like),
        ]
        if len(digits) >= 3:
            conditions.append(Booking.phone.ilike(f"%{digits}%"))
            conditions.append(func.replace(func.replace(Booking.phone, " ", ""), "-", "").ilike(f"%{digits}%"))
        query = query.where(or_(*conditions))
    if room_id is not None:
        query = query.where(Booking.room_id == room_id)
    if date_field == "stay":
        # Bookings with at least one night between the two dates.
        if date_from:
            query = query.where(Booking.check_out > date_from)
        if date_to:
            query = query.where(Booking.check_in <= date_to)
    elif date_field == "check_in":
        if date_from:
            query = query.where(Booking.check_in >= date_from)
        if date_to:
            query = query.where(Booking.check_in <= date_to)
    else:
        # "Booked on" days are the hotel's local days.
        if date_from:
            query = query.where(Booking.created_at >= local_midnight(date_from))
        if date_to:
            query = query.where(Booking.created_at < local_midnight(date_to + timedelta(days=1)))
    return query


def local_midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=settings.tz).astimezone(UTC)


def _check_dates(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to and date_to < date_from:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The “to” date must be on or after the “from” date.")


@router.get("", response_model=BookingPage)
async def list_bookings(
    admin: BookingsAdmin,
    db: DB,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status_filter: Annotated[BookingStatus | None, Query(alias="status")] = None,
    room_id: int | None = None,
    date_field: Literal["check_in", "created_at", "stay"] = "check_in",
    date_from: date | None = None,
    date_to: date | None = None,
    sort: SortKey = "created_at",
    order: Literal["asc", "desc"] = "desc",
    page: int = 1,
    page_size: int = 20,
):
    _check_dates(date_from, date_to)
    page, page_size = page_params(page, page_size)
    base = _filtered(q, room_id, date_field, date_from, date_to)

    filtered = base.subquery()
    counts_rows = await db.execute(select(filtered.c.status, func.count()).group_by(filtered.c.status))
    status_counts = {s.value: 0 for s in BookingStatus}
    for st, count in counts_rows:
        status_counts[st] = count

    query = base.where(Booking.status == status_filter.value) if status_filter else base
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    column = SORTS[sort]
    query = query.order_by(column.desc() if order == "desc" else column.asc(), Booking.id.desc())
    rows = (await db.scalars(query.offset((page - 1) * page_size).limit(page_size))).unique().all()
    return BookingPage(
        items=[to_admin(b) for b in rows],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages_for(total, page_size),
        status_counts=status_counts,
    )


@router.get("/export.csv")
async def export_bookings(
    admin: BookingsAdmin,
    db: DB,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status_filter: Annotated[BookingStatus | None, Query(alias="status")] = None,
    room_id: int | None = None,
    date_field: Literal["check_in", "created_at", "stay"] = "check_in",
    date_from: date | None = None,
    date_to: date | None = None,
):
    """Download the bookings that match the filters as a spreadsheet (CSV)."""
    _check_dates(date_from, date_to)
    query = _filtered(q, room_id, date_field, date_from, date_to)
    if status_filter:
        query = query.where(Booking.status == status_filter.value)
    rows = (await db.scalars(query.order_by(Booking.check_in, Booking.id).limit(20_000))).unique().all()

    buffer = io.StringIO()
    buffer.write("\ufeff")  # lets Excel open the file as UTF-8
    writer = csv.writer(buffer)
    writer.writerow([
        "Reference", "Status", "Room", "Check in", "Check out", "Nights", "Guests", "Title", "First name",
        "Last name", "Email", "Phone", "Total", "Payment", "Special requests", "Admin notes", "Booked on",
        "Source", "Room number", "Arrival time", "Leaving time", "Reason",
    ])
    for b in rows:
        writer.writerow([_safe(c) for c in [
            b.reference, b.status.replace("_", " "), b.room.name, bs_label(b.check_in), bs_label(b.check_out),
            b.nights, b.guests, b.title, b.first_name, b.last_name, b.email, b.phone, f"{b.total_amount:.2f}",
            f"{b.payment_status} ({b.payment_method})",
            b.special_requests, b.admin_notes, bs_date_time_label(b.created_at.astimezone(settings.tz)),
            b.source.replace("_", " "), b.unit_number or "", b.arrival_time, b.departure_time, b.status_note,
        ]])
    filename = f"bookings-{settings.today().isoformat()}.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _safe(value):
    """Text that starts with = + - @ would run as a formula when the file is opened in Excel (a guest typed it): keep it as text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


async def _get(db: DB, booking_id: int) -> Booking:
    booking = await db.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Booking not found.")
    return booking


@router.get("/{booking_id}", response_model=BookingAdmin)
async def get_booking(booking_id: int, admin: BookingsAdmin, db: DB):
    return to_admin(await _get(db, booking_id))


@router.patch("/{booking_id}", response_model=BookingAdmin)
async def update_booking(booking_id: int, data: BookingUpdate, admin: BookingsAdmin, db: DB):
    booking = await _get(db, booking_id)
    if data.status is not None:
        await change_status(db, booking, data.status.value, data.reason)
    if data.admin_notes is not None:
        booking.admin_notes = data.admin_notes
    await db.commit()
    await db.refresh(booking)
    return to_admin(booking)


@router.post("/{booking_id}/payment", response_model=BookingAdmin)
async def record_payment(booking_id: int, data: AdminPaymentUpdate, admin: BookingsAdmin, db: DB):
    """The hotel records that the guest paid (or did not pay) at reception."""
    booking = await db.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Booking not found.")
    if data.paid:
        booking.payment_status = "paid"
        booking.paid_at = datetime.now(UTC)
    else:
        booking.payment_status = "unpaid"
        booking.paid_at = None
    await db.commit()
    await db.refresh(booking)
    return to_admin(booking)
