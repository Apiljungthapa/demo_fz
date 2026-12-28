"""Bills to cancel: asking, and the admin's answer (the rules are in services/cancel.py)."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core import Actor, get_db, log_action, need, row
from ..models import BillCancel, Order, Stay
from ..services import cancel, kitchen

router = APIRouter(prefix="/bill-cancels")
person = need("pos", "rooms", "reports", "cancelbills")


def kinds(user: Actor) -> list[str]:
    """Restaurant bills are for the people of the till, room bills for the front desk; reports show both."""
    both = cancel.may_cancel(user) or "reports" in user.modules
    return [k for k, m in (("order", "pos"), ("stay", "rooms")) if both or m in user.modules]


def may_ask(user: Actor, kind: str) -> None:
    if not cancel.may_cancel(user) and {"order": "pos", "stay": "rooms"}[kind] not in user.modules:
        raise HTTPException(403, "Your account cannot do this.")


def need_admin(user: Actor = Depends(person)) -> Actor:
    if not cancel.may_cancel(user):
        raise HTTPException(403, "Your account cannot approve or reject a cancellation")
    return user


@router.get("")
def cancel_list(db: Session = Depends(get_db), user: Actor = Depends(person)):
    """What waits for an answer (all of it), and the last answers."""
    q = db.query(BillCancel).filter(BillCancel.kind.in_(kinds(user)))
    return {"pending": [row(r) for r in q.filter(BillCancel.status == "pending").order_by(BillCancel.id)],
            "done": [row(r) for r in q.filter(BillCancel.status != "pending").order_by(BillCancel.id.desc()).limit(200)],
            "can_approve": cancel.may_cancel(user)}


@router.get("/waiting")
def cancel_waiting(db: Session = Depends(get_db), user: Actor = Depends(person)):
    return {"count": db.query(func.count(BillCancel.id)).filter(BillCancel.status == "pending", BillCancel.kind.in_(kinds(user))).scalar() or 0}


@router.get("/find")
def cancel_find(bill_no: str, db: Session = Depends(get_db), user: Actor = Depends(person)):
    """A finished bill of any day, by the number printed on it."""
    no = bill_no.strip().upper()
    for kind, model in (("order", Order), ("stay", Stay)):
        bill = db.query(model).filter(model.bill_no == no).first() if no and kind in kinds(user) else None
        if bill:
            return cancel.summary(db, kind, bill)
    raise HTTPException(404, "No bill with this number")


class AskIn(BaseModel):
    kind: Literal["order", "stay"]
    id: int
    reason: str = Field(max_length=200)
    restock: bool = False  # only an admin's own cancellation uses it; otherwise it is asked when approving


@router.post("")
def cancel_ask(body: AskIn, db: Session = Depends(get_db), user: Actor = Depends(person)):
    may_ask(user, body.kind)
    req, lines = cancel.ask(db, body.kind, body.id, body.reason, user, body.restock)
    db.commit()
    return {**row(req), "kitchen_slip": kitchen.slip(lines)}


def pending(db: Session, cid: int) -> BillCancel:
    """Locks the bill first and then the request, in the same order as asking does."""
    req = db.get(BillCancel, cid)
    if not req:
        raise HTTPException(404, "Request not found")
    cancel.load(db, req.kind, req.ref_id)
    db.refresh(req, with_for_update=True)
    if req.status != "pending":
        raise HTTPException(400, "This request was already answered")
    return req


class AnswerIn(BaseModel):
    note: str = Field(default="", max_length=200)
    restock: bool = False


@router.post("/{cid}/approve")
def cancel_approve(cid: int, body: AnswerIn, db: Session = Depends(get_db), user: Actor = Depends(need_admin)):
    req = pending(db, cid)
    lines = cancel.approve(db, req, user, body.restock, body.note)
    db.commit()
    return {**row(req), "kitchen_slip": kitchen.slip(lines)}


@router.post("/{cid}/reject")
def cancel_reject(cid: int, body: AnswerIn, db: Session = Depends(get_db), user: Actor = Depends(need_admin)):
    req = pending(db, cid)
    cancel.close(req, cancel.load(db, req.kind, req.ref_id), "rejected", user, body.note)
    log_action(db, user, "bill.cancel_reject", f"Did not approve cancelling bill {cancel.named(req)} asked by {req.requested_name}", req.kind, req.ref_id, {"note": body.note})
    db.commit()
    return row(req)


@router.post("/{cid}/withdraw")
def cancel_withdraw(cid: int, db: Session = Depends(get_db), user: Actor = Depends(person)):
    """The guest pays after all: the request is taken back and the bill can be used again."""
    req = pending(db, cid)
    may_ask(user, req.kind)
    cancel.close(req, cancel.load(db, req.kind, req.ref_id), "withdrawn", user)
    log_action(db, user, "bill.cancel_withdraw", f"Took back the request to cancel bill {cancel.named(req)}", req.kind, req.ref_id)
    db.commit()
    return row(req)
