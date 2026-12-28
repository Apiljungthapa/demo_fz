"""Kitchen order tickets (KOT).

Sending a bill to the kitchen makes one ticket with what is new on the bill since the last one (a table that orders
twice has two tickets). `OrderItem.kot_qty` is how many of a line the kitchen has been told to make.
Tickets go new -> cooking -> ready -> served. A dish taken off the bill after it was sent stays on its ticket, marked
cancelled, so the cook sees it; a ticket with nothing left on it stays until the kitchen clears it (cancelled).
Prices never go to the kitchen.

A kitchen without a screen (setting `kitchen_screen` = "0") works from the printed ticket alone. Its tickets are "printed"
and stay so: nobody tells the system when food is cooked. Paper cannot change by itself, so what changes on the bill after
the ticket was printed comes back as `kitchen_slip`, which the bill screen prints for the cook.
"""
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload, selectinload

from ..core import Actor, get_settings, log_action, now, staff_names
from ..models import Counter, Kot, KotLine, Order, OrderItem, Stay

STATUSES = ("new", "cooking", "ready", "served")
BOARD_HOURS = 24  # older tickets nobody marked as served leave the board


def has_screen(db: Session) -> bool:
    return get_settings(db)["kitchen_screen"] != "0"


def screen_off(db: Session) -> None:
    """The kitchen screen is being switched off: nothing may be left waiting on it. Every ticket was also printed when it
    was sent, so the cook works on from the paper."""
    for kot in db.query(Kot).options(selectinload(Kot.lines)).filter(Kot.status.in_(("new", "cooking", "ready"))):
        if not live(kot):
            set_status(kot, "cancelled")
        else:
            set_status(kot, "served" if kot.status == "ready" else "printed")


def next_number(db: Session) -> int:
    """KOT 1, 2, 3… starting again each day."""
    key = f"KOT:{now():%Y-%m-%d}"
    c = db.get(Counter, key, with_for_update=True)
    if not c:
        c = Counter(key=key, value=0)
        db.add(c)
    c.value += 1
    db.flush()
    return c.value


def send(db: Session, order: Order, user: Actor) -> Kot:
    """A ticket with everything on the bill the kitchen does not have yet."""
    fresh = [i for i in order.items if not i.cancelled and i.qty > i.kot_qty]
    if not fresh:
        raise HTTPException(400, "Everything on this bill was already sent to the kitchen")
    kot = Kot(number=next_number(db), status="new" if has_screen(db) else "printed", created_by=user.id, created_at=now())
    for i in fresh:
        kot.lines.append(KotLine(order_item_id=i.id, name=i.name, name_ne=i.name_ne, qty=i.qty - i.kot_qty, cancelled_qty=0, note=i.note))
        i.kot_qty = i.qty
    order.kots.append(kot)
    db.flush()
    return kot


def require_all_sent(order: Order) -> None:
    """A bill is only closed once the kitchen has a ticket for everything on it, so no dish is sold without a KOT."""
    n = sum(max(0, i.qty - i.kot_qty) for i in order.items if not i.cancelled)
    if n:
        raise HTTPException(400, f"Print the KOT first: {n} on this bill not sent to the kitchen")


def left(line: KotLine) -> int:
    return line.qty - line.cancelled_qty


def live(kot: Kot) -> bool:
    return any(left(ln) > 0 for ln in kot.lines)


def take_back(db: Session, order: Order, item: OrderItem, keep: int, user: Actor) -> list[dict]:
    """The bill now has only `keep` of this line: cancel the rest in the kitchen, what is not cooked yet first.
    Returns the lines to print for the cook (tickets on paper only)."""
    gone = item.kot_qty - keep
    if gone <= 0:
        return []
    lines = [(k, ln) for k in order.kots for ln in k.lines if ln.order_item_id == item.id and left(ln) > 0]
    lines.sort(key=lambda x: (STATUSES.index(x[0].status) if x[0].status in STATUSES else 0, -x[0].id))
    remaining = gone
    touched, slip = [], []
    for kot, ln in lines:
        if remaining <= 0:
            break
        if kot.status in ("ready", "served") and user.role not in ("owner", "manager"):
            raise HTTPException(403, f"The kitchen has already prepared {item.name}. Only the manager can take it off the bill.")
        n = min(left(ln), remaining)
        ln.cancelled_qty += n
        remaining -= n
        touched.append(str(kot.number))
        if kot.status == "printed":
            slip.append({"kind": "cancel", "kot": kot.number, "name": ln.name, "qty": n, "left": left(ln)})
    item.kot_qty = keep
    log_action(db, user, "kitchen.cancel", f"Cancelled {gone} × {item.name} after it was sent to the kitchen (KOT {', '.join(touched)})", "order", order.id)
    return slip


def change_note(order: Order, item: OrderItem) -> list[dict]:
    """A changed note reaches the tickets the kitchen has not finished. Returns the lines to print, as take_back does."""
    slip = []
    for kot in order.kots:
        if kot.status in ("new", "cooking", "printed"):
            for ln in kot.lines:
                if ln.order_item_id == item.id and ln.note != item.note:
                    ln.note = item.note
                    if kot.status == "printed" and left(ln) > 0:
                        slip.append({"kind": "note", "kot": kot.number, "name": ln.name, "qty": left(ln), "note": ln.note})
    return slip


def slip(lines: list[dict], moved_from: str | None = None) -> dict | None:
    """What the cook has to be told on paper, or None when there is nothing to print."""
    return {"lines": lines, "moved_from": moved_from} if lines or moved_from else None


def bill_closed(order: Order) -> None:
    """Paid or put on the room: finished food has been handed over. Food still being cooked stays on the board
    (a takeaway is often paid first)."""
    for kot in order.kots:
        if kot.status == "ready":
            set_status(kot, "served")


def stop(order: Order) -> None:
    """A finished bill was cancelled: what is still being cooked for it shows as cancelled on the board."""
    for kot in order.kots:
        if kot.status in ("new", "cooking"):
            for ln in kot.lines:
                ln.cancelled_qty = ln.qty


def set_status(kot: Kot, status: str) -> None:
    kot.status = status
    at = now()
    if status == "new":
        kot.cooking_at = kot.ready_at = kot.served_at = None
    elif status == "cooking":  # also "back" from ready: cooking started when it first did
        kot.cooking_at, kot.ready_at, kot.served_at = kot.cooking_at or at, None, None
    elif status == "ready":
        kot.ready_at, kot.served_at = kot.ready_at or at, None
    elif status == "served":
        kot.ready_at, kot.served_at = kot.ready_at or at, at


def kot_dict(kot: Kot) -> dict:
    def iso(d):
        return d.isoformat() if d else None

    return {
        "id": kot.id, "order_id": kot.order_id, "number": kot.number, "status": kot.status, "live": live(kot),
        "created_at": iso(kot.created_at), "cooking_at": iso(kot.cooking_at), "ready_at": iso(kot.ready_at), "served_at": iso(kot.served_at),
        "lines": [{"id": ln.id, "name": ln.name, "name_ne": ln.name_ne, "qty": left(ln), "cancelled_qty": ln.cancelled_qty, "note": ln.note}
                  for ln in kot.lines],
    }


def tickets(db: Session, view: str) -> list[dict]:
    """view "active": the board (not served yet), oldest first. "today": every ticket of today, newest first."""
    q = db.query(Kot).options(selectinload(Kot.lines), joinedload(Kot.order).joinedload(Order.table))
    if view == "today":
        q = q.filter(Kot.created_at >= now().replace(hour=0, minute=0, second=0, microsecond=0)).order_by(Kot.id.desc())
    else:
        q = q.filter(Kot.status.in_(("new", "cooking", "ready")), Kot.created_at >= now() - timedelta(hours=BOARD_HOURS)).order_by(Kot.id)
    rows = q.limit(300).all()
    names = staff_names(db)
    stay_ids = {k.order.stay_id for k in rows if k.order.stay_id}
    rooms = {s.id: s.room.number for s in db.query(Stay).filter(Stay.id.in_(stay_ids))} if stay_ids else {}
    return [{**kot_dict(k), "table_name": k.order.table.name if k.order.table else None, "room_number": rooms.get(k.order.stay_id), "outlet_name": k.order.outlet_name,
             "customer": k.order.customer, "bill_status": k.order.status, "sent_by": names.get(k.created_by, "")} for k in rows]
