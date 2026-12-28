"""Shared helpers of the front desk, POS and payroll: Nepal time, business settings, tax maths, bill numbers,
login (the website's admin login, not a second one) and the permissions of each role."""
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.api.deps import authenticate, bearer
from app.core.database import SessionLocal
from app.core.permissions import MODULE_OF
from app.models import AdminUser, AuditLog, Counter, PosSetting
from app.services import audit as audit_service

from .db import get_db

log = logging.getLogger(__name__)

NPT = timezone(timedelta(hours=5, minutes=45))  # Nepal has no daylight saving


def now() -> datetime:
    """Current Nepal time as a naive datetime (the POS stores local time)."""
    return datetime.now(NPT).replace(tzinfo=None)


def today() -> date:
    return now().date()


def day_range(d: date) -> tuple[datetime, datetime]:
    return datetime.combine(d, time.min), datetime.combine(d + timedelta(days=1), time.min)


def money(x: float) -> float:
    return round(float(x or 0) + 1e-9, 2)


# ---------------------------------------------------------------- settings
DEFAULT_SETTINGS = {
    "business_name": "ForthPOS Demo Hotel",
    "business_name_ne": "फोर्थपस डेमो होटल",
    "address": "Kathmandu, Nepal",
    "phone": "",
    "pan": "",  # PAN / VAT number printed on the bill
    # "vat" = VAT registered (default). "pan" = registered for PAN only: NO VAT is charged or shown.
    "tax_mode": "vat",
    "vat_rate": "13",
    "service_rate": "10",
    "restaurant_service": "1",  # apply service charge on restaurant bills
    "room_service": "1",  # apply service charge on room bills
    "fiscal_year": "2083/84",  # change every Shrawan 1 -> bill numbers restart
    "checkin_time": "14:00",  # guests may take their room from this time on the arrival day
    "checkout_time": "12:00",  # and must leave it by this time on the last day
    "kitchen_screen": "1",  # "0" = no screen in the kitchen: tickets (KOT) are only printed, nobody marks them as cooked
    "printer_name": "",  # Windows name of the receipt printer; empty = the Windows default printer
    "bill_footer": "Thank you for staying with us! धन्यवाद, फेरि भेटौँला।",
}


def get_settings(db: Session) -> dict:
    """The business settings. Read once per request (a list of 30 bills needs them 30 times) and kept on the session."""
    cached = db.info.get("pos_settings")
    if cached is None:
        cached = dict(DEFAULT_SETTINGS)
        for r in db.query(PosSetting).all():
            if r.key in DEFAULT_SETTINGS:  # internal markers (e.g. room_charges_seeded) stay out of the settings screen
                cached[r.key] = r.value
        db.info["pos_settings"] = cached
    return dict(cached)


def set_settings(db: Session, values: dict):
    db.info.pop("pos_settings", None)
    for k, v in values.items():
        if k not in DEFAULT_SETTINGS:
            continue
        row_ = db.get(PosSetting, k)
        if row_:
            row_.value = str(v)
        else:
            db.add(PosSetting(key=k, value=str(v)))


def rates(db: Session) -> tuple[float, float, dict]:
    s = get_settings(db)
    # A PAN-only business must never charge VAT, whatever the VAT % field says.
    vat = float(s["vat_rate"] or 0) if s["tax_mode"] == "vat" else 0.0
    return vat, float(s["service_rate"] or 0), s


def tax_breakdown(base: float, vat_rate: float, sc_rate: float, use_sc: bool = True) -> dict:
    """Nepal convention: 10% service charge on the base, then 13% VAT on (base + service charge)."""
    base = money(base)
    sc = money(base * sc_rate / 100) if use_sc else 0.0
    vat = money((base + sc) * vat_rate / 100)
    return {"subtotal": base, "service_charge": sc, "vat": vat, "total": money(base + sc + vat)}


def next_bill_no(db: Session, prefix: str, fy: str) -> str:
    key = f"{prefix}:{fy}"
    c = db.get(Counter, key, with_for_update=True)  # locks the counter on MySQL, so two bills never share a number
    if not c:
        c = Counter(key=key, value=0)
        db.add(c)
    c.value += 1
    db.flush()
    return f"{prefix}-{fy.replace('/', '-')}-{c.value:05d}"


# ---------------------------------------------------------------- who is logged in, and what they may do
# What each login may open is ticked per person (see app/core/permissions.py). The routes below ask for a "module";
# the ticks turn into modules here: Front desk -> rooms, Restaurant till -> pos, Stock -> inventory, and so on.
@dataclass(frozen=True)
class Actor:
    """The logged-in person as the POS code sees them."""

    id: int
    name: str
    email: str
    role: str  # "owner", "manager" (managers and reception) or "staff": owners and managers may give discounts and cancel prepared items
    account_role: str  # admin | staff
    permissions: tuple[str, ...] = ()

    @property
    def modules(self) -> list[str]:
        return sorted({MODULE_OF[p] for p in self.permissions if p in MODULE_OF})


async def current_user(request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> Actor:
    # A short session of its own, closed before the route runs: the route then writes through its synchronous
    # session, and on SQLite an open read here would block that write.
    async with SessionLocal() as adb:
        admin: AdminUser = await authenticate(request, adb, credentials)
    role = "owner" if admin.role == "admin" else ("manager" if admin.user_type in ("manager", "reception") else "staff")
    return Actor(id=admin.id, name=admin.full_name or admin.email, email=admin.email,
                 role=role, account_role=admin.role, permissions=tuple(admin.granted))


def need(*modules: str):
    """Dependency: the logged-in role must have at least one of the modules."""

    def dep(user: Actor = Depends(current_user)) -> Actor:
        if not any(m in user.modules for m in modules):
            raise HTTPException(403, "Your account cannot do this.")
        return user

    return dep


def staff_names(db: Session) -> dict[int, str]:
    return {u.id: (u.full_name or u.email) for u in db.query(AdminUser)}


def bill_names(db: Session) -> dict[int, str]:
    """Names to print on a guest's bill: never a whole email address."""
    return {uid: name.split("@")[0] for uid, name in staff_names(db).items()}


# ---------------------------------------------------------------- activity log
def log_action(db: Session, user: Actor, action: str, summary: str, target_type: str = "", target_id: object = "", details: object = None) -> None:
    """Writes to the same activity log as the admin panel. Added to the caller's transaction, so it is saved with the change."""
    db.add(AuditLog(
        created_at=datetime.now(UTC), actor_id=user.id, actor_email=user.email[:254], actor_name=user.name[:120],
        actor_role=user.account_role[:20], action=action[:60], summary=summary[:300], target_type=target_type[:30],
        target_id=str(target_id)[:40], details=audit_service.clean_details(details) if details else None, ip="",
    ))


# ---------------------------------------------------------------- serialisation
def row(obj, **extra) -> dict:
    """SQLAlchemy object -> plain dict (datetimes become ISO strings)."""
    out = {}
    for c in inspect(obj).mapper.column_attrs:
        v = getattr(obj, c.key)
        out[c.key] = v.isoformat() if isinstance(v, (datetime, date)) else v
    out.update(extra)
    return out


PAYMENT_METHODS = {"cash", "fonepay", "esewa", "khalti", "other"}  # "other": its reference says where the money came from


def check_payments(payments: list, total: float):
    """Validate a payment list. Sum must cover the total (within a paisa)."""
    if not payments:
        raise HTTPException(400, "Add at least one payment")
    s = 0.0
    for p in payments:
        if p.method not in PAYMENT_METHODS:
            raise HTTPException(400, f"Unknown payment method {p.method}")
        p.reference = p.reference.strip()
        if len(p.reference) > 60:
            raise HTTPException(400, "The payment source is too long (60 letters at most)")
        if p.method == "other" and not p.reference:
            raise HTTPException(400, "Type where the payment came from")
        if p.amount <= 0:
            raise HTTPException(400, "Payment amount must be positive")
        s += p.amount
    if abs(s - total) > 0.011:
        raise HTTPException(400, f"Payments (Rs {s:.2f}) must equal the amount due (Rs {total:.2f})")


__all__ = ["Actor", "get_db"]
