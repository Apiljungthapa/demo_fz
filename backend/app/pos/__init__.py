"""Front desk, restaurant POS, stock and payroll. One router, mounted under /api/admin/pos by the main app."""
import logging

from fastapi import APIRouter

from app.core.database import SyncSession

from .routers import admin, cancels, insights, inventory, kitchen, payroll, pos, reservations, rooms

log = logging.getLogger(__name__)

router = APIRouter(prefix="/pos")
for _r in (admin, rooms, reservations, pos, cancels, kitchen, inventory, insights, payroll):
    router.include_router(_r.router)


def ensure_defaults() -> None:
    """At start-up: the lists and legal rules the screens need (units, charges, payroll rates). Never adds sample data."""
    from .routers.inventory import ensure_masters
    from .routers.rooms import ensure_room_charges
    from .services.payroll_seed import ensure_payroll

    try:
        with SyncSession() as db:
            ensure_masters(db)
            ensure_room_charges(db)
            ensure_payroll(db)
    except Exception:  # most likely the migrations have not been run yet; the site itself still starts
        log.exception("Could not prepare the POS defaults (have the database migrations been run?)")
