from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import delete, func, or_, select

from app.api.deps import DB, OwnerAdmin, permitted, page_params, pages_for
from app.models.audit import AuditLog
from app.schemas.admin import AuditPage, AuditRemove
from app.services import audit

ActivityAdmin = permitted("activity")

router = APIRouter(prefix="/audit", tags=["admin: activity log"])


@router.get("", response_model=AuditPage)
async def list_activity(
    admin: ActivityAdmin,
    db: DB,
    q: Annotated[str | None, Query(max_length=100)] = None,
    kind: Annotated[str | None, Query(max_length=20, pattern="^[a-z]+$")] = None,
    page: int = 1,
    page_size: int = 50,
):
    """The activity log, newest first. Entries cannot be changed; see remove_booking_entries for what can be removed."""
    page, page_size = page_params(page, page_size)
    query = select(AuditLog)
    if kind:
        query = query.where(AuditLog.action.like(f"{kind}.%"))
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(
            AuditLog.actor_email.ilike(like), AuditLog.actor_name.ilike(like), AuditLog.summary.ilike(like), AuditLog.ip.ilike(like),
        ))
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = (await db.scalars(query.order_by(AuditLog.id.desc()).offset((page - 1) * page_size).limit(page_size))).all()
    return AuditPage(items=rows, total=total, page=page, page_size=page_size, pages=pages_for(total, page_size))


@router.post("/remove")
async def remove_booking_entries(data: AuditRemove, request: Request, admin: OwnerAdmin, db: DB):
    """The owner removes entries about bookings. Logins, bills, money and staff changes always stay, and so does a note
    that entries were removed: by whom, when and how many. The bookings themselves are not touched."""
    rows = (await db.scalars(select(AuditLog).where(AuditLog.id.in_(set(data.ids))))).all()
    if any(not r.action.startswith("booking.") for r in rows):
        raise HTTPException(400, detail="Only entries about bookings can be removed.")
    if not rows:
        raise HTTPException(404, detail="These entries were already removed.")
    count = len(rows)
    bookings = sorted({int(r.target_id) for r in rows if r.target_type == "booking" and r.target_id.isdecimal()})
    await db.execute(delete(AuditLog).where(AuditLog.id.in_([r.id for r in rows])))
    # saved together with the removal: record() commits both
    await audit.record(db, action="audit.remove", summary=f"Removed {count} booking log {'entry' if count == 1 else 'entries'}",
                       actor=admin, details={"booking_ids": bookings}, ip=audit.client_ip(request))
    # record() undoes everything when the note cannot be written: then nothing was removed either
    if await db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.id.in_(set(data.ids)))):
        raise HTTPException(500, detail="The entries could not be removed. Try again.")
    return {"removed": count}
