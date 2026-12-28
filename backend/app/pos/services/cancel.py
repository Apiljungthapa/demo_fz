"""Cancelling a bill, which only an admin and the people an admin chose may do. Everyone else asks: the request waits, and the bill cannot be changed,
paid or checked out meanwhile, so what the admin approves is what was asked for.

A finished bill is never deleted. It keeps its number and its lines, counts for nothing in the sales, and stays in the
sales register marked as cancelled. The money given back is a payment of its own (kind "refund", a minus amount) on the
day it is given back. The dishes were usually cooked, so stock comes back only when the admin says so.

A room bill is one settlement with the restaurant bills that were put on the room: they are cancelled together.
"""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..core import Actor, log_action, money, now
from ..models import BillCancel, Booking, Order, Payment, Stay
from . import kitchen
from .billing import recalc_order, stay_bill
from .stock import consume_for_sale


def may_cancel(user: Actor) -> bool:
    """An owner, or somebody an owner gave "Cancel bills" to (Staff page)."""
    return "cancelbills" in user.permissions


def refuse_if_waiting(bill: Order | Stay) -> None:
    if bill.cancel_requested:
        raise HTTPException(400, "This bill is waiting for the admin to approve its cancellation. Take the request back to continue with it.")


def never_used(o: Order) -> bool:
    """A bill with nothing on it that the kitchen never heard of: a mistake, not a sale. Anyone may throw it away."""
    return not o.kots and all(i.cancelled for i in o.items)


def load(db: Session, kind: str, ref_id: int) -> Order | Stay:
    """The bill, locked until the change is saved, so it is never paid and cancelled at the same moment."""
    bill = db.get({"order": Order, "stay": Stay}[kind], ref_id, with_for_update=True)
    if not bill:
        raise HTTPException(404, "Bill not found")
    return bill


def check(db: Session, kind: str, bill: Order | Stay) -> None:
    """Whether this bill can be cancelled at all."""
    if kind == "stay":
        if bill.status == "in":
            raise HTTPException(400, "This guest has not checked out, so there is no final bill yet")
        if bill.status != "out":
            raise HTTPException(400, "This bill is already cancelled")
        return
    if bill.status == "void":
        raise HTTPException(400, "This bill is already cancelled")
    if bill.status == "charged":
        st = db.get(Stay, bill.stay_id)
        if st and st.status == "out":
            raise HTTPException(400, f"This bill was settled with the room bill {st.bill_no}. Cancel that bill instead.")


def label(kind: str, bill: Order | Stay) -> str:
    if kind == "stay":
        return f"Room {bill.room.number} · {bill.guest_name}"
    where = bill.table.name if bill.table else f"Takeaway #{bill.id}"
    return f"{where} · {bill.customer}" if bill.customer else where


def paid_so_far(db: Session, kind: str, ref_id: int) -> float:
    return money(sum(p.amount for p in db.query(Payment).filter_by(ref_type=kind, ref_id=ref_id)))


def waiting(db: Session, kind: str, ref_id: int) -> BillCancel | None:
    return db.query(BillCancel).filter_by(kind=kind, ref_id=ref_id, status="pending").with_for_update().first()


def ask(db: Session, kind: str, ref_id: int, reason: str, user: Actor, restock: bool = False) -> tuple[BillCancel, list[dict]]:
    """Ask to cancel a bill; an admin's own request is carried out at once. Returns what a cook on paper must be told, too."""
    reason = reason.strip()
    if len(reason) < 3:
        raise HTTPException(400, "Type the reason for cancelling this bill")
    bill = load(db, kind, ref_id)
    check(db, kind, bill)
    req = waiting(db, kind, ref_id)
    if req and not may_cancel(user):
        raise HTTPException(400, "This bill is already waiting for the admin's approval")
    if not req:
        if kind == "order":
            recalc_order(db, bill)
        req = BillCancel(kind=kind, ref_id=ref_id, bill_no=bill.bill_no, label=label(kind, bill)[:160],
                         amount=bill.total if kind == "order" else bill.grand_total, reason=reason[:200], status="pending",
                         requested_by=user.id, requested_name=user.name[:120], requested_at=now())
        db.add(req)
        bill.cancel_requested = True
        db.flush()
    if may_cancel(user):
        return req, approve(db, req, user, restock, "" if req.requested_by == user.id else reason)
    log_action(db, user, "bill.cancel_request", f"Asked to cancel bill {named(req)} (Rs {req.amount:,.0f}): {req.reason}", kind, ref_id)
    return req, []


def named(req: BillCancel) -> str:
    return req.bill_no or f"#{req.ref_id} ({req.label})"


def close(req: BillCancel, bill: Order | Stay, status: str, user: Actor, note: str = "") -> None:
    req.status, req.decided_by, req.decided_name, req.decided_at, req.decision_note = status, user.id, user.name[:120], now(), note.strip()[:200]
    bill.cancel_requested = False


def refund(db: Session, kind: str, ref_id: int, user: Actor) -> float:
    """Gives back what was received, the way it was received."""
    back = 0.0
    for p in db.query(Payment).filter_by(ref_type=kind, ref_id=ref_id).all():
        if p.kind != "refund" and p.amount > 0:
            db.add(Payment(ref_type=kind, ref_id=ref_id, kind="refund", method=p.method, amount=-p.amount,
                           reference=p.reference, created_at=now(), created_by=user.id))
            back += p.amount
    return money(back)


def void_order(db: Session, o: Order, reason: str, user: Actor, restock: bool) -> list[dict]:
    """The restaurant bill counts for nothing from now on. Returns the lines to print for a cook who works from paper."""
    lines = []
    if o.status == "open":  # nothing was taken from stock yet; the kitchen has to stop
        for i in o.items:
            if not i.cancelled:
                lines += kitchen.take_back(db, o, i, 0, user)
        o.closed_at = now()
    else:
        kitchen.stop(o)
        for i in o.items:
            if restock and not i.cancelled:
                consume_for_sale(db, i, user.id, restore=True)
    o.status = "void"
    o.note = f"{o.note} | VOID: {reason}".strip(" |")[:200]
    return lines


def approve(db: Session, req: BillCancel, user: Actor, restock: bool, note: str = "") -> list[dict]:
    """Only an admin comes here. Everything happens in one transaction: status, refund, stock and the record of who did it."""
    bill = load(db, req.kind, req.ref_id)
    check(db, req.kind, bill)
    lines: list[dict] = []
    if req.kind == "order":
        restock = restock and bill.status != "open"
        lines = void_order(db, bill, req.reason, user, restock)
        req.refund = refund(db, "order", bill.id, user)
    else:
        for o in db.query(Order).filter(Order.stay_id == bill.id, Order.status == "charged").with_for_update():
            void_order(db, o, req.reason, user, restock)
            db.add(BillCancel(kind="order", ref_id=o.id, bill_no=o.bill_no, with_bill=bill.bill_no, label=label("order", o)[:160], amount=o.total,
                              reason=req.reason, status="approved", restocked=restock, requested_by=req.requested_by, requested_name=req.requested_name,
                              requested_at=req.requested_at, decided_by=user.id, decided_name=user.name[:120], decided_at=now()))
        bill.status, bill.cancel_reason, bill.cancelled_by = "cancelled", req.reason, user.name[:80]
        req.refund = refund(db, "stay", bill.id, user)
        booking = db.get(Booking, bill.booking_id) if bill.booking_id else None
        if booking and booking.payment_status == "paid":  # its money was part of this bill, and has been given back
            booking.payment_status, booking.paid_at = "unpaid", None
    req.restocked = restock
    close(req, bill, "approved", user, note)
    log_action(db, user, "bill.cancel", f"Cancelled bill {named(req)} (Rs {req.amount:,.0f}, returned Rs {req.refund:,.0f}): {req.reason}", req.kind, req.ref_id,
               {"asked_by": req.requested_name, "reason": req.reason, "stock_returned": restock})
    return lines


def summary(db: Session, kind: str, bill: Order | Stay) -> dict:
    """What the person sees before cancelling: which bill, how much, and what happens with it."""
    try:
        check(db, kind, bill)
        blocked = "This bill is already waiting for the admin's approval" if bill.cancel_requested else ""
    except HTTPException as e:
        blocked = e.detail
    others = [o["bill_no"] for o in stay_bill(db, bill)["restaurant_orders"]] if kind == "stay" else []
    return {"kind": kind, "id": bill.id, "bill_no": bill.bill_no, "label": label(kind, bill), "status": bill.status,
            "amount": bill.total if kind == "order" else bill.grand_total, "paid": paid_so_far(db, kind, bill.id),
            "date": (bill.closed_at or bill.created_at if kind == "order" else bill.checkout_at or bill.checkin_at).isoformat(),
            "with_bills": others, "blocked": blocked}
