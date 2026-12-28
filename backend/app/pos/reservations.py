"""Reservations at the front desk: which numbered room is free on which nights, the hotel's check-in and check-out
times, and one summary of a booking that every screen uses.

Two levels of "is there a room?":
- per room type (Single, Double...): `availability.taken_by_night` counts bookings and walk-ins against how many rooms
  of that type exist. This is what the website sells, and it is never overbooked.
- per numbered room (101, 102...): a booking may be given a room in advance (`Booking.unit_id`). That room is then
  reserved: no other booking, walk-in, longer stay or room change may take it on those nights.
"""
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models import BOOKING_SOURCES, UPCOMING_STATUSES, AdminUser, AuditLog, Booking, Room, RoomUnit, SeasonalRate, Stay
from app.services.nepali import bs_day_label
from app.services.stay import held_until, price_nights

from .core import NPT, get_settings, money, now, today

DEFAULT_CHECKIN, DEFAULT_CHECKOUT = time(14, 0), time(12, 0)


def parse_hhmm(value: str | None, default: time | None = None) -> time | None:
    """"14:00" -> time(14, 0). Anything else gives the default."""
    try:
        h, m = (int(x) for x in str(value or "").strip().split(":"))
        return time(h, m)
    except (TypeError, ValueError):
        return default


def clean_hhmm(value: str | None) -> str:
    """A time typed on a form, as "HH:MM", or "" when empty. Refuses anything else."""
    value = (value or "").strip()
    if not value:
        return ""
    t = parse_hhmm(value)
    if t is None:
        raise HTTPException(400, "Enter the time as HH:MM, for example 14:00")
    return t.strftime("%H:%M")


def hotel_times(db: Session) -> tuple[time, time]:
    """The hotel's standard check-in and check-out times (Settings → Business)."""
    s = get_settings(db)
    return parse_hhmm(s.get("checkin_time"), DEFAULT_CHECKIN), parse_hhmm(s.get("checkout_time"), DEFAULT_CHECKOUT)


def checkout_moment(db: Session, day: date, agreed: str | None = "") -> datetime:
    """When a guest leaving on `day` must be out of the room: the time agreed with them (a late check-out), or the
    hotel's usual check-out time."""
    return datetime.combine(day, parse_hhmm(agreed) or hotel_times(db)[1])


def day_text(d: date) -> str:
    """"24 Dec (९ पौष)": both calendars, for messages."""
    return f"{d.day} {d.strftime('%b')} ({bs_day_label(d)})"


def stay_end(st: Stay) -> date:
    """The day an in-house guest gives the room back. A guest past their leaving time who is still in the room holds
    it tonight as well, until they are checked out (or their stay is made longer)."""
    return held_until(st.expected_checkout, now())


def leave_text(st: Stay) -> str:
    """"26 Dec (११ पौष) 12:00": when the guest is due to leave."""
    return f"{day_text(st.expected_checkout.date())} {st.expected_checkout:%H:%M}"


# ------------------------------------------------------------------ one numbered room
def unit_clash(db: Session, unit_id: int, start: date, end: date, *, skip_booking_id: int | None = None,
               skip_stay_id: int | None = None) -> str | None:
    """Why the numbered room cannot be used on the nights start..end (end not included), or None when it is free."""
    if end <= start:
        return None
    unit = db.get(RoomUnit, unit_id)
    return unit_reasons(db, [unit], start, end, skip_booking_id=skip_booking_id, skip_stay_id=skip_stay_id,
                        check_repair=False)[unit_id]


def _reserved_text(number: str, b: Booking) -> str:
    return f"Room {number} is reserved for {b.guest_name} ({b.reference}) from {day_text(b.check_in)} to {day_text(b.check_out)}."


def _staying_text(number: str, st: Stay) -> str:
    if st.expected_checkout < now():
        return (f"{st.guest_name} is still in room {number}, past their leaving time ({leave_text(st)}). "
                f"Check them out or move them first.")
    return f"{st.guest_name} is staying in room {number} until {day_text(stay_end(st))}."


def _room_holders(db: Session, unit_ids: list[int], *, skip_booking_id: int | None = None,
                  skip_stay_id: int | None = None) -> tuple[list[Booking], list[Stay]]:
    """In two queries: the bookings still to come that keep one of these rooms, and the guests staying in them now."""
    if not unit_ids:
        return [], []
    q = db.query(Booking).filter(Booking.unit_id.in_(unit_ids), Booking.status.in_(UPCOMING_STATUSES))
    if skip_booking_id:
        q = q.filter(Booking.id != skip_booking_id)
    s = db.query(Stay).filter(Stay.room_id.in_(unit_ids), Stay.status == "in")
    if skip_stay_id:
        s = s.filter(Stay.id != skip_stay_id)
    return q.order_by(Booking.check_in, Booking.id).all(), s.order_by(Stay.checkin_at).all()


def unit_reasons(db: Session, units: list[RoomUnit], start: date, end: date, *, skip_booking_id: int | None = None,
                 skip_stay_id: int | None = None, check_repair: bool = True,
                 holders: tuple[list[Booking], list[Stay]] | None = None) -> dict[int, str | None]:
    """For each room: why it cannot be used on the nights start..end (end not included), or None when it is free.
    One look at the database for all the rooms, however many there are."""
    bookings, stays = holders or _room_holders(db, [u.id for u in units], skip_booking_id=skip_booking_id, skip_stay_id=skip_stay_id)
    out: dict[int, str | None] = {}
    for u in units:
        reason = None
        if end > start:
            b = next((b for b in bookings if b.unit_id == u.id and b.check_in < end and b.check_out > start), None)
            if b:
                reason = _reserved_text(u.number, b)
            else:
                st = next((st for st in stays if st.room_id == u.id and st.checkin_at.date() < end and stay_end(st) > start), None)
                if st:
                    reason = _staying_text(u.number, st)
        if reason is None and check_repair and u.status == "maintenance" and start <= today():
            reason = f"Room {u.number} is under maintenance."
        out[u.id] = reason
    return out


def ensure_unit_free(db: Session, unit_id: int, start: date, end: date, **skip) -> None:
    problem = unit_clash(db, unit_id, start, end, **skip)
    if problem:
        raise HTTPException(409, problem)


def unit_options(db: Session, b: Booking) -> list[dict]:
    """Every numbered room of the booking's type, floor by floor: whether it can be given to this booking, who is in
    it now, and who else has it kept for later dates."""
    own_stay = _stay_of(db, b.id)
    units = db.query(RoomUnit).filter(RoomUnit.room_type_id == b.room_id).order_by(RoomUnit.floor, RoomUnit.number).all()
    holders = _room_holders(db, [u.id for u in units], skip_booking_id=b.id, skip_stay_id=own_stay)
    reasons = unit_reasons(db, units, b.check_in, b.check_out, holders=holders)
    bookings, stays = holders
    refs = _booking_refs(db, {st.booking_id for st in stays})
    hotel_out = hotel_times(db)[1]
    out = []
    for u in units:
        reason = reasons[u.id]
        st = next((st for st in stays if st.room_id == u.id), None)
        kept = [x for x in bookings if x.unit_id == u.id and x.check_out > today()]
        out.append({
            "id": u.id, "number": u.number, "floor": u.floor, "status": u.status, "notes": u.notes,
            "assigned": b.unit_id == u.id, "free": reason is None, "reason": reason or "",
            "maintenance_now": u.status == "maintenance",
            "now": None if st is None else {
                "stay_id": st.id, "guest_name": st.guest_name, "phone": st.phone, "guests": st.adults + st.children,
                "checkin_at": st.checkin_at.isoformat(timespec="minutes"),
                "expected_checkout": st.expected_checkout.isoformat(timespec="minutes"),
                "overdue": st.expected_checkout < now(), "booking_reference": refs.get(st.booking_id),
                "leaves_before": stay_end(st) <= b.check_in,
            },
            "reserved": [{
                "id": x.id, "reference": x.reference, "guest_name": x.guest_name, "status": x.status,
                "check_in": x.check_in.isoformat(), "check_out": x.check_out.isoformat(),
                "arrival_time": x.arrival_time, "departure_time": x.departure_time or hotel_out.strftime("%H:%M"),
                "clash": x.check_in < b.check_out and x.check_out > b.check_in,
            } for x in kept[:5]],
            "reserved_count": len(kept),
        })
    return out


def _booking_refs(db: Session, ids: set[int | None]) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict(db.query(Booking.id, Booking.reference).filter(Booking.id.in_(ids)).all())


def _stay_of(db: Session, booking_id: int) -> int | None:
    st = db.query(Stay.id).filter(Stay.booking_id == booking_id).first()
    return st[0] if st else None


# ------------------------------------------------------------------ prices
def quote_nights(db: Session, kind: Room, start: date, end: date, rate: float | None = None) -> list[dict]:
    """Price of each night, from the price list (seasonal prices included) or one agreed rate for every night."""
    if rate is not None:
        return [{"date": (start + timedelta(days=i)).isoformat(), "price": f"{Decimal(str(rate)):.2f}", "offer": None}
                for i in range((end - start).days)]
    rates = db.query(SeasonalRate).filter(SeasonalRate.room_id == kind.id, SeasonalRate.start_date <= end - timedelta(days=1),
                                          SeasonalRate.end_date >= start).all()
    return [{"date": d.isoformat(), "price": f"{p:.2f}", "offer": name} for d, p, name in price_nights(kind, rates, start, end)]


def breakdown_total(nights: list[dict]) -> Decimal:
    return sum((Decimal(n["price"]) for n in nights), Decimal("0"))


# ------------------------------------------------------------------ what the screens get
def booking_brief(b: Booking, names: dict[int, str] | None = None) -> dict:
    names = names or {}
    return {
        "id": b.id, "reference": b.reference, "status": b.status, "source": b.source,
        "source_label": BOOKING_SOURCES.get(b.source, b.source.replace("_", " ").title()),
        "title": b.title, "first_name": b.first_name, "last_name": b.last_name, "guest_name": b.guest_name,
        "phone": b.phone, "email": b.email, "room_type_id": b.room_id, "room_type": b.room.name,
        "unit_id": b.unit_id, "unit_number": b.unit_number, "check_in": b.check_in.isoformat(),
        "check_out": b.check_out.isoformat(), "nights": b.nights, "guests": b.guests, "arrival_time": b.arrival_time,
        "departure_time": b.departure_time,
        "total": float(b.total_amount), "price_breakdown": b.price_breakdown, "payment_status": b.payment_status,
        "paid_at": local_iso(b.paid_at), "special_requests": b.special_requests, "admin_notes": b.admin_notes,
        "status_note": b.status_note, "created_at": local_iso(b.created_at),
        "created_by": names.get(b.created_by) if b.created_by else None,
    }


def local_iso(moment: datetime | None) -> str | None:
    """A stored UTC moment as Nepal local time without a zone, like every other time the front desk shows."""
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(NPT).replace(tzinfo=None).isoformat(timespec="seconds")


def staff_names(db: Session, ids: set[int | None]) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: (u.full_name or u.email) for u in db.query(AdminUser).filter(AdminUser.id.in_(ids))}


def booking_history(db: Session, b: Booking) -> list[dict]:
    """Everything done to the booking, oldest first: made, approved, room given, dates changed, checked in, paid, checked out."""
    stay_ids = [str(s.id) for s in db.query(Stay.id).filter(Stay.booking_id == b.id)]
    cond = (AuditLog.target_type == "booking") & (AuditLog.target_id == str(b.id))
    if stay_ids:
        cond = or_(cond, (AuditLog.target_type == "stay") & AuditLog.target_id.in_(stay_ids))
    rows = db.query(AuditLog).filter(cond).order_by(AuditLog.id).limit(200).all()
    return [{"id": r.id, "at": local_iso(r.created_at), "who": r.actor_name or ("Guest" if r.actor_role == "guest" else r.actor_email or "System"),
             "role": r.actor_role, "action": r.action, "summary": r.summary} for r in rows]
