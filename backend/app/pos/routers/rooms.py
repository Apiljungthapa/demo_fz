"""Numbered rooms, guest check-in/out (walk-ins and website bookings) and the guest folio (extra charges, advances)."""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import ACTIVE_STATUSES, UPCOMING_STATUSES, Booking, BookingStatus
from app.models import Room as RoomType

from ..availability import ensure_walk_in_fits, lock_kind, sync_quantity, taken_by_night
from ..reservations import checkout_moment, clean_hhmm, ensure_unit_free, leave_text, stay_end
from ..core import Actor, bill_names, check_payments, get_settings, log_action, money, need, next_bill_no, now, row, today
from ..db import get_db
from ..models import FolioItem, Order, Payment, Room, RoomCharge, Setting, Stay, User
from ..services.billing import stay_bill, stay_bills

router = APIRouter(tags=["rooms"])
ROOM_STATUSES = {"available", "occupied", "cleaning", "maintenance"}


# ------------------------------------------------------------------ numbered rooms
class RoomIn(BaseModel):
    number: str = Field(min_length=1, max_length=10)
    room_type_id: int
    floor: int = Field(default=1, ge=-5, le=100)
    notes: str = Field(default="", max_length=200)


def unit_out(r: Room, **extra) -> dict:
    return row(r, type=r.type, rate=r.rate, **extra)


def stay_summary(db: Session, st: Stay, b: dict | None = None) -> dict:
    b = b or stay_bill(db, st)
    return row(st, created_by_name=bill_names(db).get(st.created_by, ""), room_number=st.room.number, due=b["due"], grand_total=b["grand_total"], paid=b["paid"], nights=b["nights"],
               overdue=st.status == "in" and st.expected_checkout < now())


@router.get("/rooms")
def list_rooms(db: Session = Depends(get_db), user: Actor = Depends(need("rooms", "pos", "dashboard", "settings"))):
    stays = {s.room_id: s for s in db.query(Stay).filter(Stay.status == "in")}
    bills = stay_bills(db, list(stays.values()))
    return [unit_out(r, stay=stay_summary(db, stays[r.id], bills[stays[r.id].id]) if r.id in stays else None)
            for r in db.query(Room).order_by(Room.number)]


@router.get("/room-types")
def room_types(db: Session = Depends(get_db), user: Actor = Depends(need("rooms", "pos", "dashboard", "settings"))):
    """The room kinds sold on the website (edited under Rooms in the admin panel)."""
    counts = dict(db.query(Room.room_type_id, func.count(Room.id)).group_by(Room.room_type_id).all())
    return [{"id": t.id, "name": t.name, "rate": float(t.price_per_night), "quantity": t.quantity, "count": counts.get(t.id, 0),
             "capacity": t.capacity}
            for t in db.query(RoomType).filter(RoomType.is_active).order_by(RoomType.sort_order, RoomType.id)]


def _unit_clean(db: Session, body: RoomIn, current: Room | None = None) -> str:
    number = body.number.strip()
    if not number:
        raise HTTPException(400, "Room number is required")
    clash = db.query(Room).filter(func.lower(Room.number) == number.lower())
    if current:
        clash = clash.filter(Room.id != current.id)
    if clash.first():
        raise HTTPException(400, "Room number already exists")
    if not db.get(RoomType, body.room_type_id):
        raise HTTPException(400, "Choose a room type")
    return number


@router.post("/rooms")
def add_room(body: RoomIn, db: Session = Depends(get_db), user: Actor = Depends(need("settings"))):
    number = _unit_clean(db, body)
    r = Room(number=number, room_type_id=body.room_type_id, floor=body.floor, notes=body.notes)
    db.add(r)
    db.flush()
    sync_quantity(db, body.room_type_id)
    log_action(db, user, "room.unit_add", f"Added room {number}", "room_unit", r.id)
    db.commit()
    db.refresh(r)
    return unit_out(r)


@router.put("/rooms/{rid}")
def edit_room(rid: int, body: RoomIn, db: Session = Depends(get_db), user: Actor = Depends(need("settings"))):
    r = db.get(Room, rid)
    if not r:
        raise HTTPException(404)
    number = _unit_clean(db, body, r)
    old_type = r.room_type_id
    if body.room_type_id != old_type:
        if r.status == "occupied":
            raise HTTPException(400, "A guest is staying in this room. Change its type after check-out.")
        if db.query(Booking).filter(Booking.unit_id == r.id, Booking.status.in_(UPCOMING_STATUSES)).first():
            raise HTTPException(400, "This room is reserved for guests who have not arrived yet. Give them another room first.")
        lock_kind(db, old_type)
        _ensure_shrink_ok(db, old_type)
    r.number, r.room_type_id, r.floor, r.notes = number, body.room_type_id, body.floor, body.notes
    db.flush()
    db.expire(r, ["room_type"])
    for t in {old_type, body.room_type_id}:
        sync_quantity(db, t)
    log_action(db, user, "room.unit_edit", f"Edited room {number}", "room_unit", r.id)
    db.commit()
    return unit_out(r)


def _ensure_shrink_ok(db: Session, room_type_id: int) -> None:
    """One numbered room of this kind is about to go: the remaining rooms must still cover every booked night."""
    kind = lock_kind(db, room_type_id)
    units = db.query(Room).filter(Room.room_type_id == room_type_id).count()
    if units <= 1:
        return  # the kind keeps its manual quantity when it has no numbered rooms left
    horizon = today() + timedelta(days=400)
    taken = taken_by_night(db, room_type_id, today(), horizon)
    if taken and max(taken.values()) > units - 1:
        raise HTTPException(409, f"Bookings need {max(taken.values())} {kind.name} rooms on some night, so a room cannot be removed.")


@router.delete("/rooms/{rid}")
def delete_room(rid: int, db: Session = Depends(get_db), user: Actor = Depends(need("settings"))):
    r = db.get(Room, rid)
    if not r:
        raise HTTPException(404)
    if db.query(Stay).filter(Stay.room_id == rid).first() or db.query(Booking).filter(Booking.unit_id == rid).first():
        raise HTTPException(400, "This room has guest history. Set it to maintenance instead of deleting it.")
    _ensure_shrink_ok(db, r.room_type_id)
    number, kind_id = r.number, r.room_type_id
    db.delete(r)
    db.flush()
    sync_quantity(db, kind_id)
    log_action(db, user, "room.unit_delete", f"Deleted room {number}", "room_unit", rid)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ quick room charges (managed list)
DEFAULT_ROOM_CHARGES = [("Laundry", "लुगा धुलाई", 300), ("Extra bed", "थप ओछ्यान", 800), ("Extra breakfast", "थप बिहानको खाजा", 350),
                        ("Taxi / pickup", "ट्याक्सी / लिन आउने", 1500), ("Late checkout", "ढिलो चेक आउट", 1000)]


def ensure_room_charges(db: Session):
    """First start only: offer the usual charges. After that the owner's list is left alone, even if emptied."""
    if not db.get(Setting, "room_charges_seeded"):
        if not db.query(RoomCharge).count():
            db.add_all(RoomCharge(name=n, name_ne=ne, price=p) for n, ne, p in DEFAULT_ROOM_CHARGES)
        db.add(Setting(key="room_charges_seeded", value="1"))
        db.commit()


class RoomChargeIn(BaseModel):
    name: str
    name_ne: str = ""
    price: float = Field(allow_inf_nan=False, default=0, ge=0)


def _charge_name(db: Session, body: RoomChargeIn, current: RoomCharge | None = None) -> str:
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Charge name is required")
    clash = db.query(RoomCharge).filter(func.lower(RoomCharge.name) == name.lower())
    if current:
        clash = clash.filter(RoomCharge.id != current.id)
    if clash.first():
        raise HTTPException(400, f'Charge "{name}" already exists')
    return name


@router.get("/room-charges")
def room_charges(db: Session = Depends(get_db), user: Actor = Depends(need("rooms", "settings"))):
    return [row(c) for c in db.query(RoomCharge).order_by(RoomCharge.id)]


@router.post("/room-charges")
def room_charge_add(body: RoomChargeIn, db: Session = Depends(get_db), user: Actor = Depends(need("settings"))):
    c = RoomCharge(name=_charge_name(db, body), name_ne=body.name_ne.strip(), price=body.price)
    db.add(c)
    db.commit()
    return row(c)


@router.put("/room-charges/{cid}")
def room_charge_edit(cid: int, body: RoomChargeIn, db: Session = Depends(get_db), user: Actor = Depends(need("settings"))):
    c = db.get(RoomCharge, cid)
    if not c:
        raise HTTPException(404)
    c.name, c.name_ne, c.price = _charge_name(db, body, c), body.name_ne.strip(), body.price
    db.commit()
    return row(c)


@router.delete("/room-charges/{cid}")
def room_charge_delete(cid: int, db: Session = Depends(get_db), user: Actor = Depends(need("settings"))):
    c = db.get(RoomCharge, cid)
    if not c:
        raise HTTPException(404)
    db.delete(c)  # charges already on guest bills keep their text
    db.commit()
    return {"ok": True}


class StatusIn(BaseModel):
    status: str
    notes: str | None = Field(default=None, max_length=200)


@router.post("/rooms/{rid}/status")
def set_room_status(rid: int, body: StatusIn, db: Session = Depends(get_db), user: Actor = Depends(need("rooms"))):
    """Housekeeping and maintenance: available, cleaning or maintenance (a guest's room becomes occupied only by check-in)."""
    r = db.get(Room, rid)
    if not r:
        raise HTTPException(404)
    if body.status not in ROOM_STATUSES or body.status == "occupied":
        raise HTTPException(400, "Invalid status (use check-in to occupy a room)")
    if db.query(Stay).filter(Stay.room_id == rid, Stay.status == "in").first():
        raise HTTPException(400, "A guest is staying in this room")
    r.status = body.status
    if body.notes is not None:
        r.notes = body.notes
    log_action(db, user, "room.status", f"Room {r.number} set to {body.status}", "room_unit", r.id)
    db.commit()
    return unit_out(r)


# ------------------------------------------------------------------ stays
class PayIn(BaseModel):
    method: str
    amount: float = Field(gt=0, le=100_000_000, allow_inf_nan=False)
    reference: str = ""


class CheckInIn(BaseModel):
    room_id: int
    guest_name: str = Field(min_length=1, max_length=120)
    phone: str = ""
    address: str = ""
    nationality: str = "Nepali"
    id_type: str = ""
    id_number: str = ""
    customer_pan: str = ""
    adults: int = Field(default=1, ge=1, le=20)
    children: int = Field(default=0, ge=0, le=20)
    nights: int = Field(default=1, ge=1, le=365)
    rate: float | None = Field(allow_inf_nan=False, default=None, ge=0)
    notes: str = ""
    advance: PayIn | None = None


def _lock_unit(db: Session, rid: int) -> Room:
    """The numbered room, locked until commit: two desks cannot give the same room to two guests."""
    unit = db.execute(select(Room).where(Room.id == rid).with_for_update()).unique().scalar_one_or_none()
    if unit is None:
        raise HTTPException(404, "Room not found")
    return unit


def _require_free(db: Session, unit: Room) -> None:
    """A guest can be put only into a room nobody is in. Says who is in it, and what the desk can do."""
    if unit.status in ("available", "cleaning"):
        return
    st = db.query(Stay).filter(Stay.room_id == unit.id, Stay.status == "in").first() if unit.status == "occupied" else None
    if st is not None and st.expected_checkout < now():
        raise HTTPException(400, f"Room {unit.number}: {st.guest_name} is still in the room, past their leaving time "
                                 f"({leave_text(st)}). Check them out, move them to another room, or choose another free room.")
    if st is not None:
        raise HTTPException(400, f"Room {unit.number}: {st.guest_name} is staying until {leave_text(st)}. Choose another free room.")
    if unit.status == "maintenance":
        raise HTTPException(400, f"Room {unit.number} is under maintenance. Choose another free room.")
    raise HTTPException(400, f"Room {unit.number} is {unit.status}")


@router.post("/stays")
def check_in(body: CheckInIn, db: Session = Depends(get_db), user: Actor = Depends(need("rooms"))):
    """Walk-in guest (no booking)."""
    room = _lock_unit(db, body.room_id)
    _require_free(db, room)
    t = now()
    expected = checkout_moment(db, t.date() + timedelta(days=body.nights))
    ensure_walk_in_fits(db, room.room_type_id, t.date(), expected.date())
    ensure_unit_free(db, room.id, t.date(), expected.date())  # a room reserved for an arriving guest is not given away
    st = Stay(
        room_id=room.id, guest_name=body.guest_name.strip(), phone=body.phone, address=body.address,
        nationality=body.nationality, id_type=body.id_type, id_number=body.id_number,
        customer_pan=body.customer_pan, adults=body.adults, children=body.children,
        rate=body.rate if body.rate is not None else room.rate, checkin_at=t, expected_checkout=expected,
        notes=body.notes, created_by=user.id,
    )
    db.add(st)
    room.status = "occupied"
    db.flush()
    if body.advance and body.advance.amount > 0:
        add_payment(db, st, body.advance, "advance", user)
    log_action(db, user, "stay.check_in", f"Checked in {st.guest_name} to room {room.number}", "stay", st.id)
    db.commit()
    return stay_detail(db, st)


@router.get("/arrivals")
def arrivals(db: Session = Depends(get_db), user: Actor = Depends(need("rooms", "dashboard"))):
    """Website bookings waiting for the front desk: confirmed ones arriving soon (or late) and the ones still to approve."""
    horizon = today() + timedelta(days=2)
    out = []
    for b in db.query(Booking).filter(Booking.status.in_([BookingStatus.confirmed.value, BookingStatus.pending.value]),
                                      Booking.check_in <= horizon).order_by(Booking.check_in, Booking.id):
        out.append({"id": b.id, "reference": b.reference, "status": b.status, "guest_name": b.guest_name, "phone": b.phone,
                    "room_type_id": b.room_id, "room_type": b.room.name, "check_in": b.check_in.isoformat(),
                    "check_out": b.check_out.isoformat(), "nights": b.nights, "guests": b.guests,
                    "total": float(b.total_amount), "payment_status": b.payment_status, "payment_method": b.payment_method,
                    "special_requests": b.special_requests, "unit_id": b.unit_id, "unit_number": b.unit_number,
                    "arrival_time": b.arrival_time, "departure_time": b.departure_time, "source": b.source})
    return out


class BookingCheckIn(BaseModel):
    room_id: int  # the numbered room
    nationality: str = "Nepali"
    id_type: str = ""
    id_number: str = ""
    address: str = ""
    customer_pan: str = ""
    notes: str = ""


@router.post("/bookings/{bid}/check-in")
def booking_check_in(bid: int, body: BookingCheckIn, db: Session = Depends(get_db), user: Actor = Depends(need("rooms"))):
    """Check in a confirmed website booking: gives the guest a numbered room and opens their bill."""
    b = db.execute(select(Booking).where(Booking.id == bid).with_for_update()).unique().scalar_one_or_none()
    if b is None:
        raise HTTPException(404, "Booking not found")
    if b.status != BookingStatus.confirmed.value:
        raise HTTPException(400, "Only a confirmed booking can be checked in" if b.status == "pending" else f"This booking is {b.status.replace('_', ' ')}")
    if b.check_in > today():
        raise HTTPException(400, f"This booking starts on {b.check_in.isoformat()}")
    if b.check_out <= today():
        raise HTTPException(400, "This booking has already ended")
    unit = _lock_unit(db, body.room_id)
    if unit.room_type_id != b.room_id:
        raise HTTPException(400, f"Room {unit.number} is a {unit.type} room. This booking is for {b.room.name}.")
    _require_free(db, unit)
    ensure_unit_free(db, unit.id, today(), b.check_out, skip_booking_id=b.id)
    t = now()
    st = Stay(
        room_id=unit.id, booking_id=b.id, guest_name=f"{b.first_name} {b.last_name}".strip(), phone=b.phone,
        address=body.address, nationality=body.nationality, id_type=body.id_type, id_number=body.id_number,
        customer_pan=body.customer_pan, adults=b.guests, children=0, rate=money(float(b.total_amount) / b.nights),
        checkin_at=t, expected_checkout=checkout_moment(db, b.check_out, b.departure_time),
        notes=(body.notes or f"{'Website booking' if b.source == 'website' else 'Reservation'} {b.reference}").strip(), created_by=user.id,
    )
    db.add(st)
    db.flush()
    if b.payment_status == "paid":  # the desk already took the money before check-in: it counts as received on the guest's bill
        db.add(Payment(ref_type="stay", ref_id=st.id, kind="advance", method="cash", amount=money(float(b.total_amount)),
                       reference=b.reference, created_at=t, created_by=user.id))
    reserved = b.unit_number
    unit.status, b.status, b.unit_id = "occupied", BookingStatus.checked_in.value, unit.id
    moved = f" (room {reserved} was reserved)" if reserved and reserved != unit.number else ""
    log_action(db, user, "booking.check_in", f"Checked in booking {b.reference} ({b.guest_name}) to room {unit.number}{moved}", "booking", b.id)
    db.commit()
    return stay_detail(db, st)


def add_payment(db: Session, st: Stay, p: PayIn, kind: str, user: User):
    check_payments([p], p.amount)
    db.add(Payment(ref_type="stay", ref_id=st.id, kind=kind, method=p.method, amount=money(p.amount),
                   reference=p.reference, created_at=now(), created_by=user.id))


def stay_detail(db: Session, st: Stay, final: bool = False) -> dict:
    return row(st, created_by_name=bill_names(db).get(st.created_by, ""), room_number=st.room.number, room_type=st.room.type,
               folio=[row(f) for f in st.folio], bill=stay_bill(db, st, final=final))


@router.get("/stays")
def list_stays(status: str | None = None, q: str | None = None, limit: int = Query(100, ge=1, le=500),
               db: Session = Depends(get_db), user: Actor = Depends(need("rooms", "pos"))):
    qry = db.query(Stay)
    if status:
        qry = qry.filter(Stay.status == status)
    if q:
        like = f"%{q.strip()}%"
        qry = qry.filter(or_(Stay.guest_name.ilike(like), Stay.phone.like(like), Stay.id_number.like(like), Stay.bill_no.like(like)))
    found = qry.order_by(Stay.id.desc()).limit(min(limit, 500)).all()
    bills = stay_bills(db, found)
    return [stay_summary(db, s, bills[s.id]) for s in found]


def get_stay(db: Session, sid: int) -> Stay:
    st = db.get(Stay, sid)
    if not st:
        raise HTTPException(404, "Stay not found")
    return st


def open_stay(db: Session, sid: int) -> Stay:
    st = get_stay(db, sid)
    if st.status != "in":
        raise HTTPException(400, "This guest has already checked out")
    return st


@router.get("/stays/{sid}")
def stay_get(sid: int, final: bool = False, db: Session = Depends(get_db), user: Actor = Depends(need("rooms", "pos"))):
    """final=true previews the bill exactly as check-out would charge it (nights actually stayed)."""
    return stay_detail(db, get_stay(db, sid), final)


class StayEdit(BaseModel):
    guest_name: str | None = None
    phone: str | None = None
    address: str | None = None
    nationality: str | None = None
    id_type: str | None = None
    id_number: str | None = None
    customer_pan: str | None = None
    adults: int | None = None
    children: int | None = None
    rate: float | None = Field(default=None, allow_inf_nan=False)
    discount: float | None = Field(default=None, allow_inf_nan=False)
    notes: str | None = None
    extend_nights: int | None = None  # +/- change to the booked nights
    leave_time: str | None = Field(default=None, max_length=5)  # "15:00" for a late check-out; "" = the hotel's usual time


@router.patch("/stays/{sid}")
def stay_edit(sid: int, body: StayEdit, db: Session = Depends(get_db), user: Actor = Depends(need("rooms"))):
    st = open_stay(db, sid)
    data = body.model_dump(exclude_unset=True)
    ext = data.pop("extend_nights", None)
    leave = data.pop("leave_time", None)
    if "discount" in data and (data["discount"] or 0) < 0:
        raise HTTPException(400, "Discount cannot be negative")
    if "rate" in data and (data["rate"] or 0) < 0:
        raise HTTPException(400, "Rate cannot be negative")
    if "guest_name" in data and not (data["guest_name"] or "").strip():
        raise HTTPException(400, "Guest name is required")
    if ext:
        new = st.expected_checkout + timedelta(days=ext)
        if new.date() <= st.checkin_at.date():
            raise HTTPException(400, "Check-out must be after check-in")
        if ext > 0:  # a longer stay must not take a room that is promised to someone else
            lock = _lock_unit(db, st.room_id)
            if st.booking_id:
                lock_kind(db, lock.room_type_id)
                taken = taken_by_night(db, lock.room_type_id, st.expected_checkout.date(), new.date(), skip_booking_id=st.booking_id)
                if taken and max(taken.values()) >= lock.room_type.quantity:
                    raise HTTPException(409, "The room is booked by another guest on those nights")
            else:
                ensure_walk_in_fits(db, lock.room_type_id, st.checkin_at.date(), new.date(), skip_stay_id=st.id)
            ensure_unit_free(db, st.room_id, st.expected_checkout.date(), new.date(), skip_stay_id=st.id, skip_booking_id=st.booking_id)
        st.expected_checkout = new
        if st.booking_id:  # the booking holds the room on the website's calendar: it follows the stay
            booking = db.get(Booking, st.booking_id)
            if booking and new.date() > booking.check_in:
                booking.check_out, booking.nights = new.date(), (new.date() - booking.check_in).days
    if leave is not None:  # the time on the last day the guest must be out by (the day itself is not changed)
        leave = clean_hhmm(leave)
        st.expected_checkout = checkout_moment(db, st.expected_checkout.date(), leave)
        if st.booking_id and (booking := db.get(Booking, st.booking_id)):
            booking.departure_time = leave
        data["leave_time"] = leave or "usual"
    for k, v in data.items():
        if k != "leave_time":
            setattr(st, k, v)
    log_action(db, user, "stay.edit", f"Changed the stay of {st.guest_name} in room {st.room.number}", "stay", st.id, data)
    db.commit()
    return stay_detail(db, st)


class FolioIn(BaseModel):
    description: str = Field(min_length=1, max_length=120)
    qty: float = Field(allow_inf_nan=False, default=1, gt=0)
    price: float = Field(allow_inf_nan=False, ge=0)


@router.post("/stays/{sid}/folio")
def folio_add(sid: int, body: FolioIn, db: Session = Depends(get_db), user: Actor = Depends(need("rooms"))):
    st = open_stay(db, sid)
    db.add(FolioItem(stay_id=st.id, created_at=now(), **body.model_dump()))
    db.commit()
    db.refresh(st)
    return stay_detail(db, st)


@router.delete("/stays/{sid}/folio/{fid}")
def folio_del(sid: int, fid: int, db: Session = Depends(get_db), user: Actor = Depends(need("rooms"))):
    st = open_stay(db, sid)
    f = db.get(FolioItem, fid)
    if not f or f.stay_id != st.id:
        raise HTTPException(404)
    db.delete(f)
    db.commit()
    db.refresh(st)
    return stay_detail(db, st)


@router.post("/stays/{sid}/payments")
def stay_pay(sid: int, body: PayIn, db: Session = Depends(get_db), user: Actor = Depends(need("rooms"))):
    """Take an advance / part-payment while the guest is in-house."""
    st = open_stay(db, sid)
    add_payment(db, st, body, "advance", user)
    log_action(db, user, "stay.payment", f"Took Rs {body.amount:,.0f} ({body.reference if body.method == 'other' else body.method}) from {st.guest_name}", "stay", st.id)
    db.commit()
    return stay_detail(db, st)


class MoveIn(BaseModel):
    room_id: int


@router.post("/stays/{sid}/move")
def stay_move(sid: int, body: MoveIn, db: Session = Depends(get_db), user: Actor = Depends(need("rooms"))):
    st = open_stay(db, sid)
    new = _lock_unit(db, body.room_id)
    if new.status != "available":
        raise HTTPException(400, "Target room is not available")
    old = st.room
    if st.booking_id and new.room_type_id != old.room_type_id:
        raise HTTPException(400, "A website booking can only move to a room of the same type")
    if not st.booking_id and new.room_type_id != old.room_type_id:
        ensure_walk_in_fits(db, new.room_type_id, st.checkin_at.date(), stay_end(st))
    ensure_unit_free(db, new.id, today(), stay_end(st), skip_booking_id=st.booking_id, skip_stay_id=st.id)
    old.status = "cleaning"
    new.status = "occupied"
    st.room_id = new.id
    if st.booking_id:
        b = db.get(Booking, st.booking_id)
        if b:
            b.unit_id = new.id
    log_action(db, user, "stay.move", f"Moved {st.guest_name} from room {old.number} to {new.number}", "stay", st.id)
    db.commit()
    db.refresh(st)
    return stay_detail(db, st)


class CancelStayIn(BaseModel):
    reason: str = ""


@router.post("/stays/{sid}/cancel")
def cancel_stay(sid: int, body: CancelStayIn, db: Session = Depends(get_db), user: Actor = Depends(need("rooms"))):
    """Undo a check-in made by mistake: the stay is kept (status 'cancelled') but never billed, and the room is free again."""
    st = open_stay(db, sid)
    paid = db.query(func.sum(Payment.amount)).filter(Payment.ref_type == "stay", Payment.ref_id == st.id).scalar() or 0
    booking = db.get(Booking, st.booking_id) if st.booking_id else None
    if booking and booking.payment_status == "paid":
        paid -= float(booking.total_amount)  # money taken on the booking stays with the booking
    if paid > 0.011:
        raise HTTPException(400, f"Rs {paid:,.0f} was already received from this guest. Use Check out to settle the bill instead.")
    if db.query(Order).filter(Order.stay_id == st.id, Order.status == "charged").first():
        raise HTTPException(400, "Restaurant bills were charged to this room. Use Check out to settle the bill instead.")
    st.status, st.checkout_at = "cancelled", now()
    st.cancel_reason, st.cancelled_by = body.reason.strip()[:200], user.name
    st.room.status = "available"
    if booking:  # the booking goes back to waiting for the guest, with the same room kept for them
        booking.status, booking.unit_id = BookingStatus.confirmed.value, st.room_id
        st.booking_id = None
        db.query(Payment).filter(Payment.ref_type == "stay", Payment.ref_id == st.id).delete()
    log_action(db, user, "stay.cancel", f"Cancelled the check-in of {st.guest_name}", "stay", st.id, {"reason": body.reason})
    db.commit()
    return {"ok": True}


class CheckoutIn(BaseModel):
    payments: list[PayIn] = []


@router.post("/stays/{sid}/checkout")
def check_out(sid: int, body: CheckoutIn, db: Session = Depends(get_db), user: Actor = Depends(need("rooms"))):
    st = open_stay(db, sid)
    if db.query(Order).filter(Order.stay_id == st.id, Order.status == "charged", Order.cancel_requested).first():
        raise HTTPException(400, "A restaurant bill of this room is waiting for the admin to approve its cancellation. Wait for the answer, or take the request back.")
    # restaurant bills still open for this guest are not charged -> must be settled first
    b = stay_bill(db, st, final=True)
    due = b["due"]
    if due > 0.011:
        check_payments(body.payments, due)
    elif body.payments:
        raise HTTPException(400, "Nothing is due - remove the payment")
    s = get_settings(db)
    t = now()
    st.status, st.checkout_at, st.nights = "out", t, b["nights"]
    st.subtotal, st.service_charge, st.vat = b["subtotal"], b["service_charge"], b["vat"]
    st.room_total, st.grand_total = b["room_total"], b["grand_total"]
    st.fiscal_year = s["fiscal_year"]
    st.bill_no = next_bill_no(db, "H", s["fiscal_year"])
    for p in body.payments:
        db.add(Payment(ref_type="stay", ref_id=st.id, kind="payment", method=p.method, amount=money(p.amount),
                       reference=p.reference, created_at=t, created_by=user.id))
    st.room.status = "cleaning"
    if st.booking_id:
        booking = db.get(Booking, st.booking_id)
        if booking:
            booking.status = BookingStatus.checked_out.value
    log_action(db, user, "stay.check_out", f"Checked out {st.guest_name} from room {st.room.number} (bill {st.bill_no})", "stay", st.id)
    db.commit()
    db.refresh(st)
    return stay_detail(db, st)
