from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class LiveEvent(Base):
    """One change somebody just made ("bookings,rooms"), so that every server process can tell its open screens.

    Rows are short-lived: only the newest few thousand are kept (see app/services/live.py). This is not a history;
    the activity log (audit_logs) is.
    """

    __tablename__ = "live_events"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True)
    topics: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
