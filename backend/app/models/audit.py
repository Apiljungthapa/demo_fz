from datetime import datetime

from sqlalchemy import JSON, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import UTCDateTime


class AuditLog(Base):
    """Who did what, and when. Rows are never changed. Only the owner can remove rows, and only those about bookings (see routes/admin/audit.py)."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_created_at", "created_at"),
        Index("ix_audit_logs_action", "action"),
        Index("ix_audit_logs_actor_id", "actor_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    # Who. The name and email are copied here, so the record stays readable if the account is deleted later.
    actor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actor_email: Mapped[str] = mapped_column(String(254), nullable=False, default="")
    actor_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    # admin, staff, guest or system
    actor_role: Mapped[str] = mapped_column(String(20), nullable=False, default="system")
    # What: booking.update, room.create, auth.login, ...
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    summary: Mapped[str] = mapped_column(String(300), nullable=False)
    target_type: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    target_id: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip: Mapped[str] = mapped_column(String(45), nullable=False, default="")
