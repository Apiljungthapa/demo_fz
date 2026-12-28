import hmac
import json
from urllib.parse import urlsplit
from datetime import UTC
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from starlette.requests import HTTPConnection
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import decode_access_token
from app.models import AdminUser, BiometricDevice, BiometricUser, Booking, MenuCategory, MenuItem, Room
from app.services import audit

DB = Annotated[AsyncSession, Depends(get_db)]

bearer = HTTPBearer(auto_error=False)

# The owner and the front desk can be logged in at the same time in one browser (for example two tabs), so each
# role has its own pair of cookies and the page says which one it is acting as in the X-Portal header.
PORTALS = ("admin", "staff")


def session_cookie(portal: str) -> str:
    """The login itself. HttpOnly: scripts on the page cannot read it."""
    return f"forthpos_session_{portal}"


def csrf_cookie(portal: str) -> str:
    """A random value the page copies into the X-CSRF-Token header (see below)."""
    return f"forthpos_csrf_{portal}"


def request_portal(request: HTTPConnection) -> str | None:
    value = request.headers.get("x-portal", "").lower()
    return value if value in PORTALS else None
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _allowed_origins() -> set[str]:
    return {o.rstrip("/") for o in settings.cors_origins} | {settings.public_site_url.rstrip("/")}


def _same_site(request: HTTPConnection, origin: str) -> bool:
    """The page that sent the change is ours: its address is the configured site, or it is the very address this
    request was sent to (so the panel also works from 127.0.0.1, a LAN address or another port). A page on another
    website always has a different address, and a browser cannot fake the Origin or Host header."""
    origin = origin.rstrip("/")
    if origin in _allowed_origins():
        return True
    host = request.headers.get("host", "")
    return bool(host) and urlsplit(origin).netloc.lower() == host.lower()


async def authenticate(request: Request, db: AsyncSession, credentials: HTTPAuthorizationCredentials | None) -> AdminUser:
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        detail="Please log in again.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    # The website logs in with the cookie. A Bearer header is for scripts and tests and needs no CSRF check,
    # because a browser never adds an Authorization header by itself.
    from_cookie = credentials is None
    if from_cookie:
        portal = request_portal(request)
        # Without the header (scripts, tests) use whichever login this browser has, the owner's first.
        token = request.cookies.get(session_cookie(portal)) if portal else next(
            (request.cookies[c] for c in map(session_cookie, PORTALS) if c in request.cookies), None
        )
    else:
        token = credentials.credentials
    if not token:
        raise unauthorized
    payload = decode_access_token(token)
    if payload is None:
        raise unauthorized

    if from_cookie and request.method not in SAFE_METHODS:
        # A cookie is sent by the browser on its own, so another website could try to make the browser
        # send changes for us (CSRF). Two checks stop that: the request must come from our own site,
        # and it must carry the random value that is signed inside the login (a foreign site cannot read it).
        origin = request.headers.get("origin")
        sent = request.headers.get("x-csrf-token", "")
        expected = str(payload.get("csrf") or "")
        if (origin and not _same_site(request, origin)) or not expected or not hmac.compare_digest(sent, expected):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Your session could not be checked. Reload the page and try again.")

    admin = await admin_for(db, payload)
    if admin is None:
        raise unauthorized
    return admin


async def admin_for(db: AsyncSession, payload: dict | None) -> AdminUser | None:
    """The account a valid login token belongs to, or None (unknown, paused, or the password changed since)."""
    if payload is None:
        return None
    try:
        admin_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        return None
    admin = await db.get(AdminUser, admin_id)
    if admin is None or not admin.is_active:
        return None
    if admin.password_changed_at is not None:
        changed = admin.password_changed_at
        if changed.tzinfo is None:
            changed = changed.replace(tzinfo=UTC)
        if payload.get("iat", 0) < int(changed.timestamp()):
            return None
    return admin


def same_site(request: HTTPConnection, origin: str) -> bool:
    return _same_site(request, origin)


async def get_current_admin(
    request: Request, db: DB, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> AdminUser:
    return await authenticate(request, db, credentials)


CurrentAdmin = Annotated[AdminUser, Depends(get_current_admin)]


def require(*permissions: str):
    """Dependency: the logged-in person must have ticked at least one of these parts (the owner has all of them)."""

    async def dep(admin: CurrentAdmin) -> AdminUser:
        if not any(p in admin.granted for p in permissions):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Your account cannot do this.")
        return admin

    return dep


def permitted(*permissions: str):
    """The logged-in account, for a route that needs one of these parts: `admin: permitted("menu")`."""
    return Annotated[AdminUser, Depends(require(*permissions))]


async def get_owner(admin: CurrentAdmin) -> AdminUser:
    """Only the owner (role "admin")."""
    if admin.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Your account cannot do this.")
    return admin


OwnerAdmin = Annotated[AdminUser, Depends(get_owner)]


def page_params(page: int, page_size: int) -> tuple[int, int]:
    return max(page, 1), min(max(page_size, 1), 100)


def pages_for(total: int, page_size: int) -> int:
    return max(1, -(-total // page_size))


# ----- Audit: every change made by an admin or staff member is written to the audit log -----------------

LABELS: dict[tuple[str, str], tuple[str, str]] = {
    ("PATCH", "/bookings/{booking_id}"): ("booking.update", "Updated booking"),
    ("POST", "/bookings/{booking_id}/payment"): ("booking.payment", "Recorded payment for booking"),
    ("GET", "/bookings/export.csv"): ("booking.export", "Downloaded the bookings spreadsheet"),
    ("POST", "/gallery"): ("gallery.add", "Added gallery photos"),
    ("PUT", "/gallery/order"): ("gallery.order", "Reordered the gallery"),
    ("PATCH", "/gallery/{photo_id}"): ("gallery.update", "Edited a gallery photo"),
    ("DELETE", "/gallery/{photo_id}"): ("gallery.delete", "Deleted a gallery photo"),
    ("POST", "/menu/categories"): ("menu.section_add", "Added a menu section"),
    ("PUT", "/menu/categories/order"): ("menu.section_order", "Reordered the menu sections"),
    ("PATCH", "/menu/categories/{category_id}"): ("menu.section_update", "Edited menu section"),
    ("DELETE", "/menu/categories/{category_id}"): ("menu.section_delete", "Deleted menu section"),
    ("PUT", "/menu/categories/{category_id}/items/order"): ("menu.dish_order", "Reordered the dishes in"),
    ("POST", "/menu/items"): ("menu.dish_add", "Added a dish"),
    ("PATCH", "/menu/items/{item_id}"): ("menu.dish_update", "Edited dish"),
    ("DELETE", "/menu/items/{item_id}"): ("menu.dish_delete", "Deleted dish"),
    ("POST", "/menu/items/{item_id}/image"): ("menu.dish_photo", "Changed the photo of dish"),
    ("DELETE", "/menu/items/{item_id}/image"): ("menu.dish_photo", "Removed the photo of dish"),
    ("PUT", "/prices"): ("price.base", "Changed room prices"),
    ("POST", "/rates"): ("price.rate_add", "Added a seasonal price"),
    ("PUT", "/rates/{rate_id}"): ("price.rate_update", "Edited a seasonal price"),
    ("DELETE", "/rates/{rate_id}"): ("price.rate_delete", "Deleted a seasonal price"),
    ("POST", "/rooms"): ("room.create", "Added a room"),
    ("PATCH", "/rooms/{room_id}"): ("room.update", "Edited room"),
    ("DELETE", "/rooms/{room_id}"): ("room.delete", "Deleted room"),
    ("POST", "/rooms/{room_id}/images"): ("room.photo_add", "Added photos to room"),
    ("PUT", "/rooms/{room_id}/images/order"): ("room.photo_order", "Reordered the photos of room"),
    ("PATCH", "/rooms/{room_id}/images/{image_id}"): ("room.photo_update", "Edited a photo of room"),
    ("DELETE", "/rooms/{room_id}/images/{image_id}"): ("room.photo_delete", "Deleted a photo of room"),
    ("POST", "/staff"): ("staff.create", "Added a staff account"),
    ("PATCH", "/staff/{staff_id}"): ("staff.update", "Changed staff account"),
    ("DELETE", "/staff/{staff_id}"): ("staff.delete", "Deleted staff account"),
    ("POST", "/biometric/devices"): ("biometric.device_add", "Added a biometric device"),
    ("PATCH", "/biometric/devices/{device_id}"): ("biometric.device_update", "Changed biometric device"),
    ("DELETE", "/biometric/devices/{device_id}"): ("biometric.device_delete", "Deleted biometric device"),
    ("POST", "/biometric/devices/{device_id}/sync"): ("biometric.sync", "Synced biometric device"),
    ("POST", "/biometric/users"): ("biometric.user_add", "Added a biometric user"),
    ("PATCH", "/biometric/users/{user_id}"): ("biometric.user_rename", "Renamed biometric user"),
    ("DELETE", "/biometric/users/{user_id}"): ("biometric.user_delete", "Deleted biometric user"),
    ("POST", "/biometric/users/{user_id}/scans"): ("biometric.scan_add", "Added a missed attendance scan"),
    ("PATCH", "/biometric/scans/{scan_id}"): ("biometric.scan_update", "Changed whether an attendance scan counts"),
}


async def _target_name(db: AsyncSession, params: dict) -> str:
    """A readable name for what is being changed, read before the change (a delete would remove it)."""
    try:
        if "booking_id" in params and (b := await db.get(Booking, int(params["booking_id"]))):
            return b.reference
        if "room_id" in params and (r := await db.get(Room, int(params["room_id"]))):
            return f"“{r.name}”"
        if "item_id" in params and (i := await db.get(MenuItem, int(params["item_id"]))):
            return f"“{i.name}”"
        if "category_id" in params and (c := await db.get(MenuCategory, int(params["category_id"]))):
            return f"“{c.title}”"
        if "device_id" in params and (d := await db.get(BiometricDevice, int(params["device_id"]))):
            return f"“{d.name}”"
        if "user_id" in params and (bu := await db.get(BiometricUser, int(params["user_id"]))):
            return f"“{bu.name}”"
        if "staff_id" in params and (u := await db.get(AdminUser, int(params["staff_id"]))):
            return f"{u.full_name or u.email} ({u.email})"
    except (TypeError, ValueError):
        pass
    return ""


async def audit_admin_action(request: Request, db: DB, admin: CurrentAdmin):
    """Added to every admin route. After a change succeeds, it is written to the audit log."""
    route = request.scope.get("route")
    path = getattr(route, "path", "").removeprefix("/api/admin")
    method = request.method
    label = LABELS.get((method, path))
    if label is None:
        yield  # reading pages is not logged
        return
    action, text = label
    params = dict(request.path_params)
    name = await _target_name(db, params)

    body = None
    if method != "GET" and request.headers.get("content-type", "").startswith("application/json"):
        try:
            raw = await request.body()
            body = json.loads(raw) if raw and len(raw) <= 20_000 else None
        except ValueError:
            body = None

    yield  # the route runs here. If it fails, nothing below runs and nothing is logged.

    summary = f"{text} {name}".strip()
    if isinstance(body, dict):
        if action == "booking.update" and body.get("status"):
            summary = f"Changed booking {name} to {str(body['status']).replace('_', ' ')}"
        elif action == "booking.payment":
            summary = f"Marked booking {name} as {'paid' if body.get('paid') else 'unpaid'}"
        elif action == "staff.update" and "is_active" in body:
            summary = f"{'Resumed' if body['is_active'] else 'Paused'} staff account {name}"
        elif action == "staff.update" and "password" in body:
            summary = f"Set a new password for staff account {name}"
    first = next(iter(params), "")
    await audit.record(
        db, action=action, summary=summary, actor=admin,
        target_type=first.removesuffix("_id"), target_id=str(params[first]) if first else "",
        details=body if isinstance(body, dict) else None, ip=audit.client_ip(request),
    )
