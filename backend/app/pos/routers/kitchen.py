"""The kitchen's screen: the tickets (KOT) the bills sent, and how far each one is."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core import Actor, need
from ..db import get_db
from ..models import Kot
from ..services import kitchen

router = APIRouter(prefix="/kitchen", tags=["kitchen"])


@router.get("/tickets")
def tickets(view: Literal["active", "today"] = "active", db: Session = Depends(get_db), user: Actor = Depends(need("kitchen"))):
    return kitchen.tickets(db, view)


class StatusIn(BaseModel):
    status: Literal["new", "cooking", "ready", "served", "cancelled"]


@router.put("/tickets/{kid}/status")
def ticket_status(kid: int, body: StatusIn, db: Session = Depends(get_db), user: Actor = Depends(need("kitchen", "pos"))):
    """Move a ticket on (or back, after a wrong tap). A waiter without the Kitchen part can only mark ready food as served."""
    kot = db.get(Kot, kid, with_for_update=True)
    if not kot:
        raise HTTPException(404, "Ticket not found")
    if "kitchen" not in user.modules and not (kot.status == "ready" and body.status == "served"):
        raise HTTPException(403, "Only the kitchen can change this ticket")
    if kot.status == "cancelled":
        raise HTTPException(400, "This ticket was cancelled")
    if kot.status == "printed" or not kitchen.has_screen(db):
        raise HTTPException(400, "This kitchen works with printed tickets only")
    if kitchen.live(kot) == (body.status == "cancelled"):
        raise HTTPException(400, "Take the dishes off the bill to cancel them" if body.status == "cancelled" else "Everything on this ticket was cancelled")
    kitchen.set_status(kot, body.status)
    db.commit()
    return kitchen.kot_dict(kot)
