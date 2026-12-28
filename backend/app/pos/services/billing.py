"""Order totals and guest-stay bills."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload, selectinload

from ..core import bill_names, day_range, money, rates, row, tax_breakdown
from ..models import BillCancel, FolioItem, Kot, Order, Payment, Stay
from .kitchen import kot_dict


def order_items_dicts(order: Order) -> list[dict]:
    return [row(i) for i in order.items if not i.cancelled]


def recalc_order(db: Session, order: Order):
    """Recompute totals for an open order. Closed orders keep their frozen totals."""
    if order.status != "open":
        return
    vat_rate, sc_rate, s = rates(db)
    sub = sum(i.price * i.qty for i in order.items if not i.cancelled)
    order.discount = min(max(order.discount or 0, 0), sub)
    t = tax_breakdown(sub - order.discount, vat_rate, sc_rate, s["restaurant_service"] == "1")
    order.subtotal = money(sub)
    order.service_charge = t["service_charge"]
    order.vat = t["vat"]
    order.total = t["total"]


def order_dict(db: Session, order: Order, pays: list | None = None, names: dict | None = None) -> dict:
    recalc_order(db, order)  # open bills always show today's tax rules, never a stale stored total
    if pays is None:
        pays = db.query(Payment).filter_by(ref_type="order", ref_id=order.id).all()
    stay = db.get(Stay, order.stay_id) if order.stay_id else None
    return row(
        order,
        table_name=order.table.name if order.table else None,
        created_by_name=(bill_names(db) if names is None else names).get(order.created_by, ""),
        items=order_items_dicts(order),
        payments=[row(p) for p in pays],
        kots=[kot_dict(k) for k in order.kots],
        room_number=stay.room.number if stay else None,
        guest_name=stay.guest_name if stay else None,
    )


def order_dicts(db: Session, query) -> list[dict]:
    """A list of bills (the open tables, today's bills) in a few queries, however many bills there are."""
    orders = query.options(selectinload(Order.items), selectinload(Order.kots).selectinload(Kot.lines), joinedload(Order.table)).all()
    pays: dict[int, list] = defaultdict(list)
    if orders:
        for p in db.query(Payment).filter(Payment.ref_type == "order", Payment.ref_id.in_([o.id for o in orders])).order_by(Payment.id):
            pays[p.ref_id].append(p)
    names = bill_names(db)
    return [order_dict(db, o, pays[o.id], names) for o in orders]


def nights_between(checkin, checkout) -> int:
    """Hotel nights = calendar nights between check-in and check-out dates (min 1)."""
    return max(1, (checkout.date() - checkin.date()).days)


@dataclass
class BillParts:
    """Restaurant bills, payments and extra charges of several stays, read together (see stay_bills)."""
    orders: dict[int, list] = field(default_factory=lambda: defaultdict(list))
    pays: dict[int, list] = field(default_factory=lambda: defaultdict(list))
    folio: dict[int, list] = field(default_factory=lambda: defaultdict(list))


def stay_bills(db: Session, stays: list[Stay]) -> dict[int, dict]:
    """The bills of many stays (a room board, a list of guests) in three queries in all, not three per guest.
    The restaurant bills are counted but not listed one by one (open one stay for that)."""
    ids = [s.id for s in stays]
    if not ids:
        return {}
    parts = BillParts()
    for o in db.query(Order).filter(Order.stay_id.in_(ids), Order.status == "charged").order_by(Order.id):
        parts.orders[o.stay_id].append(o)
    for p in db.query(Payment).filter(Payment.ref_type == "stay", Payment.ref_id.in_(ids)).order_by(Payment.id):
        parts.pays[p.ref_id].append(p)
    for f in db.query(FolioItem).filter(FolioItem.stay_id.in_(ids)).order_by(FolioItem.id):
        parts.folio[f.stay_id].append(f)
    return {s.id: stay_bill(db, s, parts=parts) for s in stays}


def stay_bill(db: Session, stay: Stay, final: bool = False, parts: BillParts | None = None) -> dict:
    """Live (or frozen, if checked out) bill for a stay."""
    from ..core import now

    vat_rate, sc_rate, s = rates(db)
    if parts is None:
        orders = db.query(Order).filter(Order.stay_id == stay.id, Order.status == "charged").order_by(Order.id).all()
        pays = db.query(Payment).filter_by(ref_type="stay", ref_id=stay.id).order_by(Payment.id).all()
        folio = stay.folio
    else:
        orders, pays, folio = parts.orders[stay.id], parts.pays[stay.id], parts.folio[stay.id]
    paid = money(sum(p.amount for p in pays))
    restaurant = money(sum(o.total for o in orders))
    cancelled_bill = stay.status == "cancelled" and stay.bill_no is not None
    if cancelled_bill:  # still shown as it was printed; its restaurant bills were cancelled with it
        ids = [i for (i,) in db.query(BillCancel.ref_id).filter(BillCancel.kind == "order", BillCancel.with_bill == stay.bill_no)]
        orders = db.query(Order).filter(Order.id.in_(ids)).order_by(Order.id).all()
        restaurant = money(sum(o.total for o in orders))
    if stay.status == "out" or cancelled_bill:
        nights = stay.nights
        room_charge = money(nights * stay.rate)
        extras = money(sum(f.qty * f.price for f in folio))
        sub, sc, vat, room_total = stay.subtotal, stay.service_charge, stay.vat, stay.room_total
        grand = stay.grand_total
    else:
        end = now()
        # Live view: bill to the later of today and the booked check-out date (expected total).
        # final=True (actual check-out): bill only the nights actually stayed.
        nights = nights_between(stay.checkin_at, end if final else max(end, stay.expected_checkout))
        room_charge = money(nights * stay.rate)
        extras = money(sum(f.qty * f.price for f in folio))
        disc = min(max(stay.discount or 0, 0), room_charge + extras)
        t = tax_breakdown(room_charge + extras - disc, vat_rate, sc_rate, s["room_service"] == "1")
        sub, sc, vat, room_total = t["subtotal"], t["service_charge"], t["vat"], t["total"]
        grand = money(room_total + restaurant)
    return {
        "nights": nights,
        "rate": stay.rate,
        "room_charge": room_charge,
        "extras": extras,
        "discount": stay.discount,
        "subtotal": sub,
        "service_charge": sc,
        "vat": vat,
        "room_total": room_total,
        "restaurant_total": restaurant,
        "restaurant_orders": [
            row(o, items=order_items_dicts(o)) for o in orders
        ] if parts is None else [row(o) for o in orders],
        "grand_total": grand,
        "paid": paid,
        "due": 0.0 if cancelled_bill else money(grand - paid),
        "payments": [row(p) for p in pays],
    }


def daily_sales(db: Session, first: date, last: date, only: list | None = None) -> dict[date, dict]:
    """Restaurant + room sales of each day from first to last (both included), in two queries for all the days.
    `only`: conditions on Order, for the bills of one restaurant; room sales are then left out."""
    days = {first + timedelta(days=i): [0.0, 0.0] for i in range((last - first).days + 1)}
    start, end = day_range(first)[0], day_range(last)[1]
    for at, total in db.query(Order.closed_at, Order.total).filter(
            Order.status.in_(["paid", "charged"]), Order.closed_at >= start, Order.closed_at < end, *(only or [])):
        days[at.date()][0] += total or 0
    for at, total in [] if only is not None else db.query(Stay.checkout_at, Stay.room_total).filter(
            Stay.status == "out", Stay.checkout_at >= start, Stay.checkout_at < end):
        days[at.date()][1] += total or 0
    return {d: {"restaurant": money(r), "rooms": money(h), "total": money(r + h)} for d, (r, h) in days.items()}


def sales_between(db: Session, start, end) -> dict:
    """Restaurant + room sales for [start, end)."""
    r = (
        db.query(func.coalesce(func.sum(Order.total), 0))
        .filter(Order.status.in_(["paid", "charged"]), Order.closed_at >= start, Order.closed_at < end)
        .scalar()
    )
    h = (
        db.query(func.coalesce(func.sum(Stay.room_total), 0))
        .filter(Stay.status == "out", Stay.checkout_at >= start, Stay.checkout_at < end)
        .scalar()
    )
    return {"restaurant": money(r), "rooms": money(h), "total": money(r + h)}
