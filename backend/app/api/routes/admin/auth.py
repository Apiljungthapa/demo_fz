import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from app.api.deps import DB, PORTALS, CurrentAdmin, csrf_cookie, request_portal, session_cookie
from app.core.config import settings
from app.core.ratelimit import login_limiter
from app.core.security import create_access_token, hash_password, verify_password
from app.models import AdminUser
from app.schemas.admin import AdminOut, LoginIn, PasswordChange, SessionOut
from app.services import audit

log = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["admin: auth"])

# Checked against when the email is unknown, so a wrong email takes as long as a wrong password.
_DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password")


def start_session(response: Response, admin: AdminUser) -> SessionOut:
    """Log in by setting two cookies (named after the role, so the owner and the front desk do not log each other out).

    forthpos_session_<role> holds the login. It is HttpOnly (scripts on the page cannot read it, so a script injected
    into the site cannot steal it), Secure on a real server (HTTPS only) and SameSite=Strict (never sent
    from another website). forthpos_csrf_<role> is the random value the page must send back in a header on changes.
    """
    token, expires, csrf = create_access_token(admin.id)
    max_age = max(int((expires - datetime.now(UTC)).total_seconds()), 1)
    common = {"max_age": max_age, "secure": settings.secure_cookies, "samesite": "strict"}
    response.set_cookie(session_cookie(admin.role), token, httponly=True, path="/api", **common)
    response.set_cookie(csrf_cookie(admin.role), csrf, httponly=False, path="/", **common)
    return SessionOut(expires_at=expires, admin=AdminOut.model_validate(admin))


@router.post("/login", response_model=SessionOut, dependencies=[Depends(login_limiter)])
async def login(data: LoginIn, request: Request, response: Response, db: DB):
    admin = (await db.scalars(select(AdminUser).where(func.lower(AdminUser.email) == data.email.lower()))).one_or_none()
    # bcrypt is slow on purpose; checking it in a worker thread keeps other requests moving.
    valid = await run_in_threadpool(verify_password, data.password, admin.password_hash if admin else _DUMMY_HASH)
    ip = audit.client_ip(request)
    if admin is None or not valid or not admin.is_active or admin.role != data.portal:
        # A staff member on the admin page (or the other way round) gets the same answer as a wrong password.
        log.warning("Failed admin login for %s", data.email)
        await audit.record(
            db, action="auth.login_failed", summary=f"Failed login for {data.email.lower()} on the {data.portal} page",
            role="guest", email=data.email.lower()[:254], ip=ip,
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="The email or password is not correct.")
    login_limiter.forgive(request)  # only failed logins count towards the limit
    admin.last_login_at = datetime.now(UTC)
    await db.commit()
    await audit.record(db, action="auth.login", summary=f"{admin.full_name or admin.email} logged in", actor=admin, ip=ip)
    return start_session(response, admin)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response):
    """End the login of the role this page is acting as (both roles when the page does not say)."""
    for portal in [request_portal(request)] if request_portal(request) else PORTALS:
        response.delete_cookie(session_cookie(portal), path="/api", secure=settings.secure_cookies, httponly=True, samesite="strict")
        response.delete_cookie(csrf_cookie(portal), path="/", secure=settings.secure_cookies, samesite="strict")


@router.get("/me", response_model=AdminOut)
async def me(admin: CurrentAdmin):
    return admin


@router.post("/change-password", response_model=SessionOut)
async def change_password(data: PasswordChange, request: Request, response: Response, admin: CurrentAdmin, db: DB):
    if not await run_in_threadpool(verify_password, data.current_password, admin.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="The current password is not correct.")
    admin.password_hash = await run_in_threadpool(hash_password, data.new_password)
    admin.password_changed_at = datetime.now(UTC)
    await db.commit()
    await audit.record(db, action="auth.password_change", summary=f"{admin.full_name or admin.email} changed their password", actor=admin, ip=audit.client_ip(request))
    return start_session(response, admin)
