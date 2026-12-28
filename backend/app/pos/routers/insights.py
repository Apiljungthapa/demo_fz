"""Dashboard + reports."""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core import Actor, day_range, money, need, now, row, today
from ..db import get_db
from app.core.config import settings as app_settings
from app.models import ACTIVE_STATUSES, Booking, BookingStatus, MenuCategory
from ..models import InvItem, MenuItem, Order, OrderItem, Outlet, Payment, Room, Stay, StockMove, User
from ..services.billing import daily_sales, stay_bills

router = APIRouter(tags=["insights"])


def parse_range(a: str | None, b: str | None) -> tuple[date, date]:
    try:
        d1 = date.fromisoformat(a) if a else today()
        d2 = date.fromisoformat(b) if b else d1
    except ValueError:
        raise HTTPException(400, "Dates must be YYYY-MM-DD")
    if d2 < d1:
        d1, d2 = d2, d1
    if (d2 - d1).days > 800:
        raise HTTPException(400, "Range too long")
    return d1, d2


# ------------------------------------------------------------------ one restaurant, or the whole hotel
# `outlet` in a report's address: nothing = the whole hotel with its rooms; "hotel" = bills in the hotel's own name;
# a number = that restaurant; "old:Name" = one that was deleted (its bills keep the name).
def of_outlet(db: Session, outlet: str | None) -> list | None:
    """Conditions on Order for the bills of one restaurant; None for the whole hotel."""
    if not outlet:
        return None
    if outlet == "hotel":
        return [Order.outlet_id.is_(None), Order.outlet_name == ""]
    if outlet.startswith("old:"):
        return [Order.outlet_id.is_(None), Order.outlet_name == outlet[4:]]
    if not (outlet.isdecimal() and len(outlet) < 10 and db.get(Outlet, int(outlet))):
        raise HTTPException(400, "That restaurant no longer exists. Choose another one.")
    return [Order.outlet_id == int(outlet)]


def paid_for(q, only: list | None):
    """Payments of one restaurant's own bills. Bills put on a room are paid with the room, so they are not in here."""
    return q if only is None else q.join(Order, (Payment.ref_type == "order") & (Payment.ref_id == Order.id)).filter(*only)


def sales_by_outlet(db: Session, orders: list[Order]) -> list[dict]:
    """A renamed restaurant is one line, under its present name. The hotel's own line has no name."""
    names = {x.id: x.name for x in db.query(Outlet)}
    out: dict = {}
    for o in orders:
        r = out.setdefault(o.outlet_id or o.outlet_name, {"name": names.get(o.outlet_id, o.outlet_name), "bills": 0, "amount": 0.0})
        r["bills"] += 1
        r["amount"] = money(r["amount"] + o.total)
    return sorted(out.values(), key=lambda r: -r["amount"])


@router.get("/reports/outlets")
def report_outlets(db: Session = Depends(get_db), user: Actor = Depends(need("reports", "dashboard"))):
    """The choices for "which restaurant". Empty for a hotel with only one: there is nothing to choose."""
    old = [n for (n,) in db.query(Order.outlet_name).filter(Order.outlet_id.is_(None), Order.outlet_name != "").distinct()]
    out = [{"key": str(x.id), "name": x.name, "name_ne": x.name_ne} for x in db.query(Outlet).order_by(Outlet.id)]
    out += [{"key": "old:" + n, "name": n, "name_ne": "", "deleted": True} for n in sorted(old)]
    return [{"key": "hotel", "name": "", "name_ne": ""}, *out] if out else []


@router.get("/dashboard")
def dashboard(outlet: str | None = None, db: Session = Depends(get_db), user: Actor = Depends(need("dashboard"))):
    t0 = today()
    a, b = day_range(t0)

    only = of_outlet(db, outlet)  # one restaurant: its sales, money, open bills and best sellers. The rest is the hotel's.
    week = daily_sales(db, t0 - timedelta(days=6), t0, only)  # the last 7 days, today included
    sales_today, sales_yday = week[t0], week[t0 - timedelta(days=1)]

    by_method = {m: money(v) for m, v in paid_for(db.query(Payment.method, func.sum(Payment.amount)), only)
                 .filter(Payment.created_at >= a, Payment.created_at < b).group_by(Payment.method)}

    rooms = db.query(Room).all()
    counts = {s: 0 for s in ("available", "occupied", "cleaning", "maintenance")}
    for r in rooms:
        counts[r.status] = counts.get(r.status, 0) + 1
    in_house = db.query(Stay).filter(Stay.status == "in").all()
    arrivals = db.query(Stay).filter(Stay.checkin_at >= a, Stay.checkin_at < b).count()
    departures = [s for s in in_house if s.expected_checkout.date() <= t0]

    open_orders = db.query(Order).filter(Order.status == "open", *(only or [])).all()
    closed_today = db.query(Order).filter(Order.status.in_(["paid", "charged"]), Order.closed_at >= a, Order.closed_at < b).all()
    series = [{"date": d.isoformat(), **week[d]} for d in sorted(week)]

    week_start = day_range(t0 - timedelta(days=6))[0]
    top = (
        db.query(OrderItem.name, func.sum(OrderItem.qty), func.sum(OrderItem.qty * OrderItem.price))
        .join(Order, Order.id == OrderItem.order_id)
        .filter(Order.status.in_(["paid", "charged"]), Order.closed_at >= week_start, OrderItem.cancelled == False, *(only or []))  # noqa: E712
        .group_by(OrderItem.name).order_by(func.sum(OrderItem.qty * OrderItem.price).desc()).limit(6).all()
    )

    low = [i for i in db.query(InvItem).filter(InvItem.active, InvItem.reorder_level > 0)
           if i.stock <= i.reorder_level]
    low.sort(key=lambda i: i.stock / i.reorder_level if i.reorder_level else 0)

    guests = []
    bills = stay_bills(db, in_house)
    for s in in_house:
        bl = bills[s.id]
        guests.append({"id": s.id, "guest_name": s.guest_name, "room": s.room.number, "due": bl["due"],
                       "expected_checkout": s.expected_checkout.isoformat(), "nights": bl["nights"]})

    pending_bookings = db.query(func.count(Booking.id)).filter(Booking.status == BookingStatus.pending.value).scalar() or 0
    bookings = {
        "pending": pending_bookings,
        "arrivals_today": db.query(func.count(Booking.id)).filter(Booking.status.in_([BookingStatus.confirmed.value, BookingStatus.pending.value]), Booking.check_in == t0).scalar() or 0,
        "departures_today": db.query(func.count(Booking.id)).filter(Booking.status == BookingStatus.checked_in.value, Booking.check_out == t0).scalar() or 0,
        "upcoming_confirmed": db.query(func.count(Booking.id)).filter(Booking.status == BookingStatus.confirmed.value, Booking.check_in >= t0).scalar() or 0,
    }
    housekeeping = {"cleaning": counts.get("cleaning", 0), "maintenance": counts.get("maintenance", 0)}

    return {
        "bookings": bookings,
        "housekeeping": housekeeping,
        "today": sales_today,
        "yesterday": sales_yday,
        "by_outlet": sales_by_outlet(db, closed_today),
        "collected_by_method": by_method,
        "rooms": {"total": len(rooms), **counts,
                  "occupancy_pct": round(100 * counts["occupied"] / len(rooms)) if rooms else 0,
                  "guests_in_house": sum(s.adults + s.children for s in in_house),
                  "arrivals_today": arrivals, "departures_due": len(departures)},
        "open_orders": {"count": len(open_orders), "amount": money(sum(o.total for o in open_orders))},
        "series": series,
        "top_items": [{"name": n, "qty": int(q), "amount": money(v)} for n, q, v in top],
        "low_stock": [{"id": i.id, "name": i.name, "name_ne": i.name_ne, "stock": i.stock,
                       "unit": i.unit, "reorder_level": i.reorder_level} for i in low[:10]],
        "low_stock_count": len(low),
        "stock_value": money(sum(i.stock * i.cost for i in db.query(InvItem).filter(InvItem.active))),
        "guests": sorted(guests, key=lambda g: g["room"]),
    }


# ------------------------------------------------------------------ reports
@router.get("/reports/sales")
def report_sales(date_from: str | None = None, date_to: str | None = None, outlet: str | None = None,
                 db: Session = Depends(get_db), user: Actor = Depends(need("reports"))):
    d1, d2 = parse_range(date_from, date_to)
    start, end = day_range(d1)[0], day_range(d2)[1]
    only = of_outlet(db, outlet)

    days = {}
    cur = d1
    while cur <= d2:
        days[cur.isoformat()] = {"date": cur.isoformat(), "restaurant": 0.0, "rooms": 0.0, "vat": 0.0,
                                 "service_charge": 0.0, "bills": 0}
        cur += timedelta(days=1)

    orders = db.query(Order).filter(Order.status.in_(["paid", "charged"]), Order.closed_at >= start, Order.closed_at < end, *(only or [])).all()
    for o in orders:
        d = days[o.closed_at.date().isoformat()]
        d["restaurant"] += o.total
        d["vat"] += o.vat
        d["service_charge"] += o.service_charge
        d["bills"] += 1
    stays = [] if only is not None else db.query(Stay).filter(Stay.status == "out", Stay.checkout_at >= start, Stay.checkout_at < end).all()
    for s in stays:
        d = days[s.checkout_at.date().isoformat()]
        d["rooms"] += s.room_total
        d["vat"] += s.vat
        d["service_charge"] += s.service_charge
        d["bills"] += 1
    rows = []
    for d in days.values():
        for k in ("restaurant", "rooms", "vat", "service_charge"):
            d[k] = money(d[k])
        d["total"] = money(d["restaurant"] + d["rooms"])
        rows.append(d)

    # one row per method; "other" has one per source ("IME Pay" and "ime pay" are the same source)
    methods: dict[tuple, dict] = {}
    for m, ref, v, c in (paid_for(db.query(Payment.method, Payment.reference, func.sum(Payment.amount), func.count()), only)
                         .filter(Payment.created_at >= start, Payment.created_at < end).group_by(Payment.method, Payment.reference)):
        source = ref if m == "other" else ""
        r = methods.setdefault((m, source.casefold()), {"method": m, "reference": source, "amount": 0.0, "count": 0})
        r["amount"] = money(r["amount"] + v)
        r["count"] += c
    by_method = sorted(methods.values(), key=lambda r: -r["amount"])

    on_room = [o.total for o in orders if o.status == "charged"]  # sold, but paid later with the room

    by_cat = [{"category": c, "qty": int(q), "amount": money(v)} for c, q, v in
              db.query(func.coalesce(MenuCategory.title, "Other"), func.sum(OrderItem.qty), func.sum(OrderItem.qty * OrderItem.price))
              .select_from(OrderItem).join(Order, Order.id == OrderItem.order_id)
              .outerjoin(MenuItem, MenuItem.id == OrderItem.menu_item_id).outerjoin(MenuCategory, MenuCategory.id == MenuItem.category_id)
              .filter(Order.status.in_(["paid", "charged"]), Order.closed_at >= start, Order.closed_at < end,
                      OrderItem.cancelled == False, *(only or []))  # noqa: E712
              .group_by(func.coalesce(MenuCategory.title, "Other")).order_by(func.sum(OrderItem.qty * OrderItem.price).desc())]

    top = [{"name": n, "qty": int(q), "amount": money(v)} for n, q, v in
           db.query(OrderItem.name, func.sum(OrderItem.qty), func.sum(OrderItem.qty * OrderItem.price))
           .join(Order, Order.id == OrderItem.order_id)
           .filter(Order.status.in_(["paid", "charged"]), Order.closed_at >= start, Order.closed_at < end,
                   OrderItem.cancelled == False, *(only or []))  # noqa: E712
           .group_by(OrderItem.name).order_by(func.sum(OrderItem.qty).desc()).limit(20)]

    tot = {k: money(sum(r[k] for r in rows)) for k in ("restaurant", "rooms", "vat", "service_charge", "total")}
    tot["bills"] = sum(r["bills"] for r in rows)
    return {"from": d1.isoformat(), "to": d2.isoformat(), "days": rows, "totals": tot,
            "by_method": by_method, "by_outlet": sales_by_outlet(db, orders), "on_room": {"count": len(on_room), "amount": money(sum(on_room))}, "by_category": by_cat, "top_items": top}


@router.get("/reports/sales-book")
def report_sales_book(date_from: str | None = None, date_to: str | None = None, outlet: str | None = None,
                      db: Session = Depends(get_db), user: Actor = Depends(need("reports"))):
    """Invoice-by-invoice register (bill no, sales, service charge, taxable value, VAT) for the accountant / IRD.
    Each bill also lists the items on it (dishes for a restaurant bill; the room nights and extras for a room bill)."""
    d1, d2 = parse_range(date_from, date_to)
    start, end = day_range(d1)[0], day_range(d2)[1]
    only = of_outlet(db, outlet)
    out = []
    for o in db.query(Order).filter((Order.status.in_(["paid", "charged"])) | ((Order.status == "void") & Order.bill_no.isnot(None)),
                                       Order.closed_at >= start, Order.closed_at < end, *(only or [])):
        sales = money(o.subtotal - o.discount)
        out.append({"bill_no": o.bill_no, "date": o.closed_at.isoformat(), "type": "Restaurant", "outlet": o.outlet_name,
                    "customer": o.customer, "pan": o.customer_pan,
                    "sales": sales, "discount": o.discount, "service_charge": o.service_charge,
                    "taxable": money(sales + o.service_charge), "vat": o.vat, "total": o.total,
                    "charged_to_room": o.status == "charged", "cancelled": o.status == "void",
                    "items": [{"name": i.name, "qty": i.qty, "price": i.price, "amount": money(i.price * i.qty)}
                              for i in o.items if not i.cancelled]})
    for s in [] if only is not None else db.query(Stay).filter((Stay.status == "out") | ((Stay.status == "cancelled") & Stay.bill_no.isnot(None)),
                                   Stay.checkout_at >= start, Stay.checkout_at < end):
        out.append({"bill_no": s.bill_no, "date": s.checkout_at.isoformat(), "type": "Room", "outlet": "",
                    "customer": s.guest_name, "pan": s.customer_pan, "sales": s.subtotal, "discount": s.discount,
                    "service_charge": s.service_charge, "taxable": money(s.subtotal + s.service_charge),
                    "vat": s.vat, "total": s.room_total, "charged_to_room": False, "cancelled": s.status == "cancelled",
                    "items": [{"name": f"Room {s.room.number}", "qty": s.nights, "price": s.rate, "amount": money(s.nights * s.rate), "unit": "night"},
                              *({"name": f.description, "qty": f.qty, "price": f.price, "amount": money(f.qty * f.price)} for f in s.folio)]})
    for r in out:
        if r["cancelled"]:  # the number stays in the register, so none is missing; the bill counts for nothing
            r["cancelled_total"] = r["total"]
            r.update(dict.fromkeys(("sales", "discount", "service_charge", "taxable", "vat", "total"), 0.0))
            r["items"] = [{**i, "amount": 0.0} for i in r["items"]]
    out.sort(key=lambda r: r["date"])
    return out


def outlet_stock(db: Session, start: datetime, end: datetime, only: list) -> list[dict]:
    """What one restaurant's bills took from the store. The store itself (bought, wasted, left) is shared by the hotel."""
    moves = [(int(m.ref[6:]), m) for m in db.query(StockMove).filter(
        StockMove.kind.in_(("sale", "return")), StockMove.ref.like("order:%"), StockMove.created_at >= start, StockMove.created_at < end)
        if m.ref[6:].isdecimal()]
    ids, mine = sorted({oid for oid, _ in moves}), set()
    for n in range(0, len(ids), 500):
        mine |= {oid for (oid,) in db.query(Order.id).filter(Order.id.in_(ids[n:n + 500]), *only)}
    used: dict[int, list[float]] = {}
    for oid, m in moves:
        if oid in mine:
            u = used.setdefault(m.item_id, [0.0, 0.0])
            u[0] -= m.qty
            u[1] -= m.qty * (m.unit_cost or 0)
    items = db.query(InvItem).filter(InvItem.id.in_(used)).order_by(InvItem.category, InvItem.name) if used else []
    return [{"id": i.id, "name": i.name, "name_ne": i.name_ne, "category": i.category, "unit": i.unit,
             "used": round(used[i.id][0], 4), "cost": money(used[i.id][1])} for i in items if abs(used[i.id][0]) > 1e-9]


@router.get("/reports/stock")
def report_stock(date_from: str | None = None, date_to: str | None = None, outlet: str | None = None,
                 db: Session = Depends(get_db), user: Actor = Depends(need("reports", "inventory"))):
    d1, d2 = parse_range(date_from, date_to)
    start, end = day_range(d1)[0], day_range(d2)[1]
    only = of_outlet(db, outlet)
    if only is not None:
        return {"from": d1.isoformat(), "to": d2.isoformat(), "items": outlet_stock(db, start, end, only)}
    moves = {}
    for item_id, kind, q in (db.query(StockMove.item_id, StockMove.kind, func.sum(StockMove.qty))
                             .filter(StockMove.created_at >= start, StockMove.created_at < end)
                             .group_by(StockMove.item_id, StockMove.kind)):
        moves.setdefault(item_id, {})[kind] = q
    items = []
    for i in db.query(InvItem).filter(InvItem.active).order_by(InvItem.category, InvItem.name):
        m = moves.get(i.id, {})
        items.append({"id": i.id, "name": i.name, "name_ne": i.name_ne, "category": i.category, "unit": i.unit,
                      "stock": i.stock, "cost": i.cost, "value": money(i.stock * i.cost),
                      "purchased": m.get("purchase", 0) + m.get("opening", 0), "used": -(m.get("sale", 0) + m.get("return", 0) + m.get("use", 0)),
                      "wasted": -m.get("waste", 0), "adjusted": m.get("adjust", 0)})
    return {"from": d1.isoformat(), "to": d2.isoformat(), "items": items,
            "total_value": money(sum(i["value"] for i in items)),
            "waste_value": money(sum(i["wasted"] * i["cost"] for i in items))}


@router.get("/reports/occupancy")
def report_occupancy(date_from: str | None = None, date_to: str | None = None,
                     db: Session = Depends(get_db), user: Actor = Depends(need("reports"))):
    """Per night: rooms the hotel has, rooms taken by bookings and walk-ins, and the occupancy percentage."""
    d1, d2 = parse_range(date_from, date_to)
    total = db.query(func.count(Room.id)).scalar() or 0
    # A guest who has a stay counts for the nights they really slept here (an early check-out or an extension changes it);
    # a booking still waiting for its guest counts for the nights it is booked.
    with_stay = {bid for (bid,) in db.query(Stay.booking_id).filter(Stay.booking_id.isnot(None))}
    bookings = [(a, b) for bid, a, b in db.query(Booking.id, Booking.check_in, Booking.check_out).filter(
        Booking.status.in_((BookingStatus.confirmed.value, BookingStatus.checked_in.value, BookingStatus.checked_out.value)),
        Booking.check_in <= d2, Booking.check_out > d1) if bid not in with_stay]
    stays = list(db.query(Stay.checkin_at, Stay.checkout_at, Stay.expected_checkout, Stay.status).filter(
        (Stay.status.in_(("in", "out"))) | (Stay.bill_no.isnot(None)), Stay.checkin_at < day_range(d2)[1]))  # a guest whose bill was cancelled did sleep here
    days, cur = [], d1
    while cur <= d2:
        taken = sum(1 for a, b in bookings if a <= cur < b)
        for a, b, expected, status in stays:
            end = (b or expected) if status != "in" else expected
            taken += 1 if a.date() <= cur < max(end.date(), a.date() + timedelta(days=1)) else 0
        days.append({"date": cur.isoformat(), "rooms": total, "occupied": taken,
                     "occupancy_pct": round(100 * taken / total) if total else 0})
        cur += timedelta(days=1)
    avg = round(sum(d["occupancy_pct"] for d in days) / len(days)) if days else 0
    return {"from": d1.isoformat(), "to": d2.isoformat(), "days": days, "average_pct": avg}


@router.get("/reports/bookings")
def report_bookings(date_from: str | None = None, date_to: str | None = None,
                    db: Session = Depends(get_db), user: Actor = Depends(need("reports"))):
    """Website bookings whose stay starts in the range: how many in each state, and the value of the ones that count."""
    d1, d2 = parse_range(date_from, date_to)
    rows = db.query(Booking.status, func.count(Booking.id), func.coalesce(func.sum(Booking.total_amount), 0)).filter(
        Booking.check_in >= d1, Booking.check_in <= d2).group_by(Booking.status).all()
    by_status = {s.value: {"count": 0, "amount": 0.0} for s in BookingStatus}
    for st, c, amount in rows:
        by_status[st] = {"count": c, "amount": money(float(amount))}
    revenue = sum(by_status[s]["amount"] for s in ("confirmed", "checked_in", "checked_out"))
    return {"from": d1.isoformat(), "to": d2.isoformat(), "by_status": by_status, "booked_value": money(revenue),
            "timezone": app_settings.hotel_timezone}
