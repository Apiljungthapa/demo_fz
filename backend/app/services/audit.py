"""The audit log: a permanent record of who did what.

Writing the log must never break the thing being logged, so failures here are reported and swallowed.
"""

import logging
import re
from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AdminUser
from app.models.audit import AuditLog

log = logging.getLogger(__name__)

SECRET_KEY = re.compile(r"pass|secret|token|key", re.IGNORECASE)


def client_ip(request: Request) -> str:
    # Behind nginx, uvicorn already replaces the address with the visitor's real one.
    return (request.client.host if request.client else "")[:45]


def clean_details(value: object, depth: int = 0) -> object:
    """Keep what was changed, but never passwords, and keep long text short."""
    if isinstance(value, dict) and depth < 3:
        return {str(k)[:40]: ("(hidden)" if SECRET_KEY.search(str(k)) else clean_details(v, depth + 1)) for k, v in list(value.items())[:30]}
    if isinstance(value, list) and depth < 3:
        return [clean_details(v, depth + 1) for v in value[:20]]
    if isinstance(value, str):
        return value if len(value) <= 200 else value[:200] + "…"
    if isinstance(value, bool | int | float) or value is None:
        return value
    return str(value)[:200]


async def record(
    db: AsyncSession,
    *,
    action: str,
    summary: str,
    actor: AdminUser | None = None,
    role: str | None = None,
    email: str = "",
    name: str = "",
    target_type: str = "",
    target_id: str = "",
    details: object | None = None,
    ip: str = "",
) -> None:
    try:
        db.add(AuditLog(
            created_at=datetime.now(UTC),
            actor_id=actor.id if actor else None,
            actor_email=(actor.email if actor else email)[:254],
            actor_name=(actor.full_name if actor else name)[:120],
            actor_role=(actor.role if actor else role or "system")[:20],
            action=action[:60], summary=summary[:300], target_type=target_type[:30], target_id=str(target_id)[:40],
            details=clean_details(details) if details else None, ip=ip[:45],
        ))
        await db.commit()
    except Exception:
        log.exception("Could not write the audit log for %s", action)
        await db.rollback()
