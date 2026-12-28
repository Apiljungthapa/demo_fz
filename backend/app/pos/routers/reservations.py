"""Reservations at the front desk: the room board and calendar, giving a booking its numbered room in advance,
bookings taken by phone or at the desk, changing dates, no-shows, and the full history of each booking."""
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ACTIVE_STATUSES, BOOKING_SOURCES, UPCOMING_STATUSES, Booking, BookingStatus
from app.models.booking import GUEST_TITLES
from app.models import Room as RoomType
from app.schemas.booking import PHONE_RE
from app.services.bookings import allowed_statuses, apply_status, new_reference, status_problem

from ..availability import lock_kind, taken_by_night, taken_by_type
from ..core import Actor, log_action, need, now, today
from ..db import get_db
from ..models import Room, Stay
from ..reservations import (
    booking_brief, booking_history, breakdown_total, checkout_moment, clean_hhmm, day_text, ensure_unit_free, hotel_times,
    quote_nights, staff_names, stay_end, unit_clash, unit_options, unit_reasons,
)
from ..services.billing import stay_bill, stay_bills

router = APIRouter(tags=["reservations"])
# Front desk (Rooms) or Bookings ticked: both look after guests' reservations.
Desk = need("rooms", "bookings")
MAX_NIGHTS = 365
MANUAL_SOURCES = Literal["phone", "walk_in", "email", "agent", "other"]
Title = Literal["Mr", "Mrs", "Ms", "Miss", "Dr", "Mx"]
assert set(Title.__args__) == set(GUEST_TITLES)


def _lock_booking(db: Session, bid: int) -> Booking:
    b = db.execute(select(Booking).where(Booking.id == bid).with_for_update()).unique().scalar_one_or_none()
    if b is None:
        raise HTTPException(404, "Booking not found")
    return b


def _lock_unit(db: Session, rid: int) -> Room:
    unit = db.execute(select(Room).where(Room.id == rid).with_for_update()).unique().scalar_one_or_none()
    if unit is None:
        raise HTTPException(404, "Room not found")
    return unit


def _check_dates(check_in: date, check_out: date, *, allow_past_start: bool = False) -> None:
    if check_in < today() and not allow_past_start:
        raise HTTPException(400, "The arrival date cannot be in the past")
    if check_out <= check_in:
        raise HTTPException(400, "Check-out must be at least one day after check-in")
    if (check_out - check_in).days > MAX_NIGHTS:
        raise HTTPException(400, f"A reservation can be at most {MAX_NIGHTS} nights")


def _ensure_type_free(db: Session, kind: RoomType, start: date, end: date, skip_booking_id: int | None = None) -> None:
    """Every night must still have a room of this type left (bookings + walk-ins below the number of rooms)."""
    lock_kind(db, kind.id)
    taken = taken_by_night(db, kind.id, start, end, skip_booking_id=skip_booking_id)
    full = sorted(n for n, c in taken.items() if c >= kind.quantity)
    if full:
        raise HTTPException(409, f"All {kind.name} rooms are taken on {day_text(full[0])}. Choose other dates or another room type.")


def _check_unit_for(db: Session, unit: Room, kind_id: int, start: date, end: date, skip_booking_id: int | None = None) -> None:
    if unit.room_type_id != kind_id:
        raise HTTPException(400, f"Room {unit.number} is a {unit.type} room. Choose a room of the booked type.")
    if unit.status == "maintenance" and start <= today():
        raise HTTPException(409, f"Room {unit.number} is under maintenance.")
    ensure_unit_free(db, unit.id, start, end, skip_booking_id=skip_booking_id)


def _clean_email(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    try:
        return validate_email(value, check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise HTTPException(400, "Enter an email address like name@example.com, or leave it empty") from None


def _clean_phone(value: str) -> str:
    value = (value or "").strip()
    digits = "".join(ch for ch in value if ch.isdigit())
    if not PHONE_RE.match(value) or not 7 <= len(digits) <= 15:
        raise HTTPException(400, "Enter a phone number with 7 to 15 digits")
    return value


def _detail(db: Session, b: Booking) -> dict:
    out = booking_brief(b, staff_names(db, {b.created_by}))
    st = db.query(Stay).filter(Stay.booking_id == b.id).first()
    bill = stay_bill(db, st) if st is not None and st.status == "in" else None
    out["stay"] = None if st is None else {
        "id": st.id, "status": st.status, "room_number": st.room.number, "floor": st.room.floor,
        "checkin_at": st.checkin_at.isoformat(), "expected_checkout": st.expected_checkout.isoformat(),
        "checkout_at": st.checkout_at.isoformat() if st.checkout_at else None, "bill_no": st.bill_no,
        "guests": st.adults + st.children, "overdue": st.status == "in" and st.expected_checkout < now(),
        "total": bill["grand_total"] if bill else st.grand_total, "paid": bill["paid"] if bill else None,
        "due": bill["due"] if bill else 0,
    }
    checkin_t, checkout_t = hotel_times(db)
    out["checkin_time"], out["checkout_time"] = checkin_t.strftime("%H:%M"), checkout_t.strftime("%H:%M")
    out["allowed_statuses"] = allowed_statuses(b.status, b.check_in)
    out["can_check_in"] = b.status == BookingStatus.confirmed.value and b.check_in <= today() < b.check_out
    out["history"] = booking_history(db, b)
    return out


# ------------------------------------------------------------------ the board and the calendar
@router.get("/reservations")
def reservations(start: date | None = None, days: int = Query(14, ge=1, le=62), db: Session = Depends(get_db),
                 user: Actor = Depends(need("rooms", "bookings", "dashboard"))):
    """Everything the room board and the calendar show for the nights start..start+days: the numbered rooms, the
    bookings still to arrive (with the room given to them, if any), the guests in the house, and how many rooms of each
    type are left each night."""
    start = start or today()
    end = start + timedelta(days=days)
    checkin_t, checkout_t = hotel_times(db)
    rows = (db.query(Booking).filter(Booking.status.in_(UPCOMING_STATUSES), Booking.check_in < end, Booking.check_out > start)
            .order_by(Booking.check_in, Booking.id).all())
    # Bookings whose dates have passed without the guest ever checking in: the desk should mark them as no-shows.
    stale = (db.query(Booking).filter(Booking.status.in_(UPCOMING_STATUSES), Booking.check_out <= today())
             .order_by(Booking.check_in.desc()).limit(50).all())
    names = staff_names(db, {b.created_by for b in rows + stale})

    stays = []
    since = datetime.combine(start, datetime.min.time())
    found = db.query(Stay).filter(Stay.checkin_at < datetime.combine(end, datetime.min.time()),
                                  or_(Stay.status == "in", (Stay.status == "out") & (Stay.checkout_at >= since))).all()
    bills = stay_bills(db, [st for st in found if st.status == "in"])
    for st in found:
        last = stay_end(st) if st.status == "in" else (st.checkout_at or st.expected_checkout).date()
        if st.status == "out" and max(last, st.checkin_at.date() + timedelta(days=1)) <= start:
            continue  # left before these nights (a guest still in the house is always listed, even on their last morning)
        bill = bills.get(st.id)
        stays.append({"id": st.id, "booking_id": st.booking_id, "unit_id": st.room_id, "room_number": st.room.number,
                      "guest_name": st.guest_name, "phone": st.phone, "status": st.status, "checkin_at": st.checkin_at.isoformat(),
                      "expected_checkout": st.expected_checkout.isoformat(),
                      "checkout_at": st.checkout_at.isoformat() if st.checkout_at else None, "end": last.isoformat(),
                      "overdue": st.status == "in" and st.expected_checkout < now(),
                      "due": bill["due"] if bill else 0})

    units = [{"id": u.id, "number": u.number, "floor": u.floor, "status": u.status, "room_type_id": u.room_type_id,
              "type": u.type, "notes": u.notes} for u in db.query(Room).order_by(Room.floor, Room.number)]
    types = []
    taken_all = taken_by_type(db, start, end)
    for k in db.query(RoomType).order_by(RoomType.sort_order, RoomType.id):
        taken = taken_all.get(k.id, {})
        types.append({"id": k.id, "name": k.name, "quantity": k.quantity, "active": k.is_active, "rate": float(k.price_per_night),
                      "capacity": k.capacity,
                      "free": {(start + timedelta(days=i)).isoformat(): max(0, k.quantity - taken.get(start + timedelta(days=i), 0)) for i in range(days)}})
    return {"today": today().isoformat(), "start": start.isoformat(), "end": end.isoformat(),
            "checkin_time": checkin_t.strftime("%H:%M"), "checkout_time": checkout_t.strftime("%H:%M"),
            "units": units, "types": types, "bookings": [booking_brief(b, names) for b in rows],
            "stale": [booking_brief(b, names) for b in stale], "stays": stays}


@router.get("/reservations/quote")
def quote(room_type_id: int, check_in: date, check_out: date, rate: float | None = Query(None, ge=0, le=10_000_000),
          skip_booking_id: int | None = None, db: Session = Depends(get_db), user: Actor = Depends(Desk)):
    """Price and availability for a reservation being typed in, and which numbered rooms are free for all its nights."""
    kind = db.get(RoomType, room_type_id)
    if kind is None:
        raise HTTPException(404, "Room type not found")
    if check_out <= check_in or (check_out - check_in).days > MAX_NIGHTS:
        return {"problem": "Choose a check-out date after the check-in date.", "nights": [], "total": 0, "available": False, "free_units": []}
    taken = taken_by_night(db, kind.id, check_in, check_out, skip_booking_id=skip_booking_id)
    left = kind.quantity - max(taken.values(), default=0)
    nights = quote_nights(db, kind, check_in, check_out, rate)
    units = db.query(Room).filter(Room.room_type_id == kind.id).order_by(Room.floor, Room.number).all()
    reasons = unit_reasons(db, units, check_in, check_out, skip_booking_id=skip_booking_id)
    free_units = [{"id": u.id, "number": u.number, "floor": u.floor, "status": u.status, "free": reasons[u.id] is None,
                   "reason": reasons[u.id] or ""} for u in units]
    full = sorted(n for n, c in taken.items() if c >= kind.quantity)
    problem = None
    if check_in < today():
        problem = "The arrival date cannot be in the past."
    elif full:
        problem = f"All {kind.name} rooms are taken on {day_text(full[0])}."
    return {"problem": problem, "available": left > 0 and not problem, "rooms_left": max(left, 0), "capacity": kind.capacity,
            "nights": nights, "total": float(breakdown_total(nights)), "regular_rate": float(kind.price_per_night),
            "free_units": free_units}


# ------------------------------------------------------------------ one booking
@router.get("/bookings/{bid}")
def booking_detail(bid: int, db: Session = Depends(get_db), user: Actor = Depends(Desk)):
    b = db.get(Booking, bid)
    if b is None:
        raise HTTPException(404, "Booking not found")
    return _detail(db, b)


@router.get("/bookings/{bid}/rooms")
def booking_rooms(bid: int, db: Session = Depends(get_db), user: Actor = Depends(Desk)):
    """Every numbered room of the booked type, on any floor, and whether it is free for all the booked nights."""
    b = db.get(Booking, bid)
    if b is None:
        raise HTTPException(404, "Booking not found")
    checkin_t, checkout_t = hotel_times(db)
    return {"booking_id": b.id, "room_type": b.room.name, "unit_id": b.unit_id, "can_assign": b.status in UPCOMING_STATUSES,
            "today": today().isoformat(), "checkin_time": checkin_t.strftime("%H:%M"), "checkout_time": checkout_t.strftime("%H:%M"),
            "rooms": unit_options(db, b)}


class AssignIn(BaseModel):
    unit_id: int | None = None  # None: take the room back (the booking waits for a room again)


@router.post("/bookings/{bid}/room")
def assign_room(bid: int, body: AssignIn, db: Session = Depends(get_db), user: Actor = Depends(Desk)):
    """Reserve a numbered room for the booking before the guest arrives (or change / take back that room)."""
    b = _lock_booking(db, bid)
    if b.status not in UPCOMING_STATUSES:
        raise HTTPException(400, "A room can be given in advance only to a booking that is waiting for the guest. "
                                 "A guest who has checked in changes room with “Change room”.")
    old = b.unit_number
    if body.unit_id is None:
        if old is None:
            return _detail(db, b)
        if b.status == BookingStatus.confirmed.value:
            raise HTTPException(409, f"A confirmed booking keeps a room number. Choose another room for {b.guest_name}, "
                                     f"or move the booking back to waiting first.")
        b.unit_id = None
        log_action(db, user, "booking.room", f"Took room {old} back from booking {b.reference} ({b.guest_name})", "booking", b.id)
    else:
        unit = _lock_unit(db, body.unit_id)
        if unit.id == b.unit_id:
            return _detail(db, b)
        _check_unit_for(db, unit, b.room_id, b.check_in, b.check_out, skip_booking_id=b.id)
        b.unit_id = unit.id
        text = (f"Changed the room of booking {b.reference} ({b.guest_name}) from {old} to {unit.number}" if old
                else f"Reserved room {unit.number} for booking {b.reference} ({b.guest_name})")
        log_action(db, user, "booking.room", text, "booking", b.id, {"room": unit.number, "before": old})
    db.commit()
    db.refresh(b)
    return _detail(db, b)


# ------------------------------------------------------------------ bookings taken by the desk
class ReservationIn(BaseModel):
    room_type_id: int
    unit_id: int | None = None
    check_in: date
    check_out: date
    guests: int = Field(default=1, ge=1, le=20)
    title: Title = "Mr"
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(default="", max_length=80)
    phone: str = Field(min_length=6, max_length=32)
    email: str = Field(default="", max_length=254)
    source: MANUAL_SOURCES = "phone"
    arrival_time: str = Field(default="", max_length=5)
    departure_time: str = Field(default="", max_length=5)  # a late check-out agreed with the guest; "" = the usual time
    special_requests: str = Field(default="", max_length=1000)
    admin_notes: str = Field(default="", max_length=4000)
    rate: float | None = Field(default=None, ge=0, le=10_000_000, allow_inf_nan=False)  # an agreed price per night
    # confirmed needs a room number; left out: confirmed when a room is chosen, otherwise waiting
    status: Literal["confirmed", "pending"] | None = None
    paid: bool = False


@router.post("/reservations")
def create_reservation(body: ReservationIn, db: Session = Depends(get_db), user: Actor = Depends(Desk)):
    """A booking taken by phone, email, an agent or at the desk. Held exactly like a website booking."""
    _check_dates(body.check_in, body.check_out)
    kind = db.get(RoomType, body.room_type_id)
    if kind is None:
        raise HTTPException(404, "Room type not found")
    if body.guests > kind.capacity:
        raise HTTPException(400, f"The {kind.name} sleeps up to {kind.capacity}. Choose a larger room or make two reservations.")
    first, last = body.first_name.strip(), body.last_name.strip()
    if not first:
        raise HTTPException(400, "Enter the guest's name")
    phone, email, arrival = _clean_phone(body.phone), _clean_email(body.email), clean_hhmm(body.arrival_time)
    departure = clean_hhmm(body.departure_time)
    status = body.status or ("confirmed" if body.unit_id else "pending")
    if status == "confirmed" and not body.unit_id:
        raise HTTPException(400, "Choose a room number to confirm the reservation, or save it as waiting.")
    _ensure_type_free(db, kind, body.check_in, body.check_out)
    unit = None
    if body.unit_id:
        unit = _lock_unit(db, body.unit_id)
        _check_unit_for(db, unit, kind.id, body.check_in, body.check_out)
    nights = quote_nights(db, kind, body.check_in, body.check_out, body.rate)
    total = breakdown_total(nights)
    for _ in range(5):
        b = Booking(
            reference=new_reference(), room_id=kind.id, check_in=body.check_in, check_out=body.check_out, nights=len(nights),
            guests=body.guests, title=body.title, first_name=first, last_name=last, email=email, phone=phone,
            special_requests=body.special_requests.strip(), admin_notes=body.admin_notes.strip(), total_amount=total,
            price_breakdown=[{"date": n["date"], "price": n["price"]} for n in nights], status=status, source=body.source,
            arrival_time=arrival, departure_time=departure, unit_id=unit.id if unit else None, created_by=user.id,
            payment_status="paid" if body.paid else "unpaid", paid_at=datetime.now(UTC) if body.paid else None,
        )
        try:
            with db.begin_nested():
                db.add(b)
                db.flush()
        except IntegrityError:
            continue  # the reference was taken; draw another
        how = BOOKING_SOURCES[body.source].split(" (")[0].lower()
        log_action(db, user, "booking.create",
                   f"New reservation {b.reference} ({how}) for {b.guest_name}: {kind.name}"
                   f"{f', room {unit.number}' if unit else ''}, {day_text(b.check_in)} → {day_text(b.check_out)}",
                   "booking", b.id, {"source": body.source, "status": status, "total": f"{total:.2f}", "paid": body.paid})
        db.commit()
        db.refresh(b)
        return _detail(db, b)
    raise HTTPException(503, "Could not save the reservation. Please try again.")


class ReservationEdit(BaseModel):
    room_type_id: int | None = None
    check_in: date | None = None
    check_out: date | None = None
    guests: int | None = Field(default=None, ge=1, le=20)
    title: Title | None = None
    first_name: str | None = Field(default=None, max_length=80)
    last_name: str | None = Field(default=None, max_length=80)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=254)
    arrival_time: str | None = Field(default=None, max_length=5)
    departure_time: str | None = Field(default=None, max_length=5)
    special_requests: str | None = Field(default=None, max_length=1000)
    admin_notes: str | None = Field(default=None, max_length=4000)
    rate: float | None = Field(default=None, ge=0, le=10_000_000, allow_inf_nan=False)  # one agreed price for every night


def _time_change(label: str, old: str, new: str, usual: str) -> str:
    return f"{label} {old or f'usual ({usual})'} → {new or f'usual ({usual})'}"


@router.patch("/bookings/{bid}")
def edit_reservation(bid: int, body: ReservationEdit, db: Session = Depends(get_db), user: Actor = Depends(Desk)):
    """Change a booking before the guest arrives: dates, room type, number of guests, contact details, arrival and
    leaving time. Nights that stay keep the price they were booked at; new nights take today's price list (or the
    agreed rate). For a guest already in the house only the leaving time (a late check-out) and the notes change here."""
    b = _lock_booking(db, bid)
    data = body.model_dump(exclude_unset=True)
    if b.status == BookingStatus.checked_in.value and set(data) <= {"departure_time", "admin_notes"}:
        return _edit_in_house(db, b, data, user)
    if b.status not in UPCOMING_STATUSES:
        raise HTTPException(400, "Only a booking that is waiting for the guest can be changed here. "
                                 "A checked-in guest's stay is changed on their bill.")
    changes: list[str] = []
    ci, co = data.get("check_in") or b.check_in, data.get("check_out") or b.check_out
    kind = b.room
    if data.get("room_type_id") and data["room_type_id"] != b.room_id:
        kind = db.get(RoomType, data["room_type_id"])
        if kind is None:
            raise HTTPException(404, "Room type not found")
    dates_changed = (ci, co) != (b.check_in, b.check_out)
    type_changed = kind.id != b.room_id
    if dates_changed:
        _check_dates(ci, co, allow_past_start=ci == b.check_in)
    guests = data.get("guests") or b.guests
    if guests > kind.capacity:
        raise HTTPException(400, f"The {kind.name} sleeps up to {kind.capacity}.")
    if dates_changed or type_changed:
        _ensure_type_free(db, kind, ci, co, skip_booking_id=b.id)
        if b.unit_id and not type_changed:
            problem = unit_clash(db, b.unit_id, ci, co, skip_booking_id=b.id)
            if problem:
                raise HTTPException(409, f"{problem} Take room {b.unit_number} back from this booking (or give it another room) first.")

    if dates_changed or type_changed or data.get("rate") is not None:
        if data.get("rate") is not None:
            nights = quote_nights(db, kind, ci, co, data["rate"])
        else:
            fresh = quote_nights(db, kind, ci, co)
            kept = {} if type_changed else {n["date"]: n["price"] for n in b.price_breakdown}
            nights = [{"date": n["date"], "price": kept.get(n["date"], n["price"])} for n in fresh]
        total = breakdown_total(nights)
        if total != b.total_amount and b.payment_status == "paid":
            raise HTTPException(409, f"This booking is marked as paid (Rs {b.total_amount:,.0f}) and the new price is "
                                     f"Rs {total:,.0f}. Mark it as unpaid first, then take the new amount.")
        if total != b.total_amount:
            changes.append(f"price Rs {b.total_amount:,.0f} → Rs {total:,.0f}")
        b.price_breakdown = [{"date": n["date"], "price": n["price"]} for n in nights]
        b.total_amount, b.nights = total, len(nights)
    if dates_changed:
        changes.append(f"dates {day_text(b.check_in)} → {day_text(b.check_out)} became {day_text(ci)} → {day_text(co)}")
        b.check_in, b.check_out = ci, co
    if type_changed:
        changes.append(f"room type {b.room.name} → {kind.name}")
        if b.unit_id:
            changes.append(f"room {b.unit_number} taken back")
            b.unit_id = None
        if b.status == BookingStatus.confirmed.value:  # confirmed needs a room of the new type: it waits for one again
            b.status = BookingStatus.pending.value
            changes.append("back to waiting until a room of the new type is kept and the booking confirmed again")
        b.room_id = kind.id
    if guests != b.guests:
        changes.append(f"guests {b.guests} → {guests}")
        b.guests = guests
    if "title" in data and data["title"]:
        b.title = data["title"]
    if data.get("first_name") is not None:
        if not data["first_name"].strip():
            raise HTTPException(400, "Enter the guest's name")
        b.first_name = data["first_name"].strip()
    if data.get("last_name") is not None:
        b.last_name = data["last_name"].strip()
    if data.get("phone") is not None and data["phone"].strip() != b.phone:
        b.phone = _clean_phone(data["phone"])
        changes.append("phone")
    if data.get("email") is not None and data["email"].strip().lower() != b.email:
        b.email = _clean_email(data["email"])
        changes.append("email")
    if data.get("arrival_time") is not None:
        t = clean_hhmm(data["arrival_time"])
        if t != b.arrival_time:
            changes.append(f"arrival time {b.arrival_time or '—'} → {t or '—'}")
            b.arrival_time = t
    if data.get("departure_time") is not None:
        t = clean_hhmm(data["departure_time"])
        if t != b.departure_time:
            changes.append(_time_change("leaving time", b.departure_time, t, hotel_times(db)[1].strftime("%H:%M")))
            b.departure_time = t
    if data.get("special_requests") is not None:
        b.special_requests = data["special_requests"].strip()
    if data.get("admin_notes") is not None:
        b.admin_notes = data["admin_notes"].strip()
    log_action(db, user, "booking.edit", f"Changed booking {b.reference} ({b.guest_name})" + (f": {'; '.join(changes)}" if changes else ""),
               "booking", b.id, {k: str(v) for k, v in data.items()})
    db.commit()
    db.expire(b)
    return _detail(db, db.get(Booking, bid))


def _edit_in_house(db: Session, b: Booking, data: dict, user: Actor) -> dict:
    """A guest in the house: agree a late (or early) check-out on the last day, or change the notes."""
    changes: list[str] = []
    if data.get("departure_time") is not None:
        t = clean_hhmm(data["departure_time"])
        st = db.query(Stay).filter(Stay.booking_id == b.id, Stay.status == "in").with_for_update().first()
        if t != b.departure_time:
            changes.append(_time_change("leaving time", b.departure_time, t, hotel_times(db)[1].strftime("%H:%M")))
            b.departure_time = t
        if st is not None:  # the room is held until the new time on the guest's last day
            st.expected_checkout = checkout_moment(db, st.expected_checkout.date(), t)
    if data.get("admin_notes") is not None:
        b.admin_notes = data["admin_notes"].strip()
    log_action(db, user, "booking.edit", f"Changed booking {b.reference} ({b.guest_name})" + (f": {'; '.join(changes)}" if changes else ""),
               "booking", b.id, {k: str(v) for k, v in data.items()})
    db.commit()
    db.expire(b)
    return _detail(db, db.get(Booking, b.id))


class StatusIn(BaseModel):
    status: Literal["pending", "confirmed", "cancelled", "no_show"]
    reason: str = Field(default="", max_length=200)


STATUS_TEXT = {"confirmed": "Confirmed", "pending": "Moved back to waiting for approval", "cancelled": "Cancelled",
               "no_show": "Marked as a no-show"}


@router.post("/bookings/{bid}/status")
def booking_status(bid: int, body: StatusIn, db: Session = Depends(get_db), user: Actor = Depends(Desk)):
    """Approve, cancel, mark as a no-show, or reopen a booking (the same rules as the Bookings page)."""
    b = _lock_booking(db, bid)
    if body.status == b.status:
        return _detail(db, b)
    problem = status_problem(b, body.status, today())
    if problem:
        raise HTTPException(409, problem)
    if b.status not in ACTIVE_STATUSES and body.status in ACTIVE_STATUSES:  # reopening: the room must still be free
        _ensure_type_free(db, b.room, b.check_in, max(b.check_out, b.check_in + timedelta(days=1)), skip_booking_id=b.id)
    room = b.unit_number
    apply_status(b, body.status, body.reason if body.status in ("cancelled", "no_show") else None)
    text = f"{STATUS_TEXT[body.status]} booking {b.reference} ({b.guest_name})"
    if room and b.unit_id is None:
        text += f", room {room} given back"
    if body.reason.strip():
        text += f". Reason: {body.reason.strip()}"
    log_action(db, user, "booking.status", text, "booking", b.id, {"status": body.status, "reason": body.reason})
    db.commit()
    db.refresh(b)
    return _detail(db, b)


class PaidIn(BaseModel):
    paid: bool


@router.post("/bookings/{bid}/payment")
def booking_paid(bid: int, body: PaidIn, db: Session = Depends(get_db), user: Actor = Depends(Desk)):
    """The guest paid the whole booking before arriving (it is counted on their bill at check-in), or that was a mistake."""
    b = _lock_booking(db, bid)
    if b.status not in UPCOMING_STATUSES:
        raise HTTPException(400, "Payment for a guest who has checked in is taken on their room bill.")
    if body.paid == (b.payment_status == "paid"):
        return _detail(db, b)
    b.payment_status, b.paid_at = ("paid", datetime.now(UTC)) if body.paid else ("unpaid", None)
    log_action(db, user, "booking.payment", f"Marked booking {b.reference} ({b.guest_name}) as {'paid' if body.paid else 'unpaid'}"
               f" (Rs {b.total_amount:,.0f})", "booking", b.id)
    db.commit()
    return _detail(db, b)
