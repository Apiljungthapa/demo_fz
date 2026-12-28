"""Business settings (name, tax, bill numbers) and the logged-in person's permissions."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core import DEFAULT_SETTINGS, Actor, current_user, get_settings, log_action, need, set_settings
from ..db import get_db
from ..models import Order
from ..reservations import clean_hhmm
from .. import printing
from ..services import kitchen
from ..services.billing import recalc_order

router = APIRouter(tags=["admin"])


@router.get("/me")
def me(user: Actor = Depends(current_user)):
    return {"id": user.id, "name": user.name, "email": user.email, "role": user.role, "account_role": user.account_role,
            "modules": user.modules, "permissions": list(user.permissions)}


class PrintIn(BaseModel):
    lines: list[str] = Field(max_length=600)
    copies: int = 1


@router.get("/printers")
def printers(user: Actor = Depends(current_user)):
    """The printers Windows knows about (empty unless the server runs on Windows)."""
    try:
        return {"supported": printing.supported(), "default": printing.default_printer() if printing.supported() else "", "printers": printing.list_printers()}
    except printing.PrinterError as e:
        raise HTTPException(e.status, str(e))


@router.post("/print")
def print_bill(body: PrintIn, db: Session = Depends(get_db), user: Actor = Depends(need("rooms", "pos", "kitchen"))):
    """Print the bill on the receipt printer installed in Windows."""
    try:
        name = printing.print_lines([s[:200] for s in body.lines], get_settings(db).get("printer_name", ""), body.copies)
    except printing.PrinterError as e:
        raise HTTPException(e.status, str(e))
    log_action(db, user, "bill.print", f"Printed a bill on {name}")
    db.commit()
    return {"printer": name}


@router.get("/settings")
def read_settings(db: Session = Depends(get_db), user: Actor = Depends(current_user)):
    return get_settings(db)


class SettingsIn(BaseModel):
    model_config = {"extra": "ignore"}
    business_name: str | None = None
    business_name_ne: str | None = None
    address: str | None = None
    phone: str | None = None
    pan: str | None = None
    tax_mode: str | None = None
    vat_rate: str | float | None = None
    service_rate: str | float | None = None
    restaurant_service: str | None = None
    room_service: str | None = None
    fiscal_year: str | None = None
    checkin_time: str | None = None
    checkout_time: str | None = None
    bill_footer: str | None = None
    printer_name: str | None = None
    kitchen_screen: Literal["0", "1"] | None = None


@router.put("/settings")
def write_settings(body: SettingsIn, db: Session = Depends(get_db), user: Actor = Depends(need("settings"))):
    data = body.model_dump(exclude_none=True)
    if "tax_mode" in data and data["tax_mode"] not in ("vat", "pan"):
        raise HTTPException(400, "tax_mode must be 'vat' or 'pan'")
    for key in ("vat_rate", "service_rate"):
        if key in data:
            try:
                if not 0 <= float(data[key]) <= 100:
                    raise ValueError
                data[key] = f"{float(data[key]):g}"
            except ValueError:
                raise HTTPException(400, "Rates must be a number between 0 and 100") from None
    for key in ("checkin_time", "checkout_time"):
        if key in data:
            data[key] = clean_hhmm(data[key]) or DEFAULT_SETTINGS[key]
    if data.get("kitchen_screen") == "0" and kitchen.has_screen(db):
        kitchen.screen_off(db)
    set_settings(db, data)
    db.flush()
    # VAT / service-charge changes must reach bills that are already open, or the screen and the till disagree
    for o in db.query(Order).filter(Order.status == "open"):
        recalc_order(db, o)
    log_action(db, user, "settings.update", "Changed the business and tax settings", "settings", "", data)
    db.commit()
    return get_settings(db)
