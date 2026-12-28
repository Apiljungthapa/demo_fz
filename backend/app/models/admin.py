from datetime import datetime

from sqlalchemy import JSON, Boolean, String, true
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.permissions import ALL_PERMISSIONS, LEGACY_STAFF_PERMISSIONS
from app.models.mixins import TimestampMixin, UTCDateTime


def _type_for_role(context) -> str:
    """An account made without a type is an owner if it is an admin, otherwise reception (what staff always were)."""
    return "owner" if context.get_current_parameters().get("role", "admin") == "admin" else "reception"


class AdminUser(TimestampMixin, Base):
    __tablename__ = "admin_users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    # "admin" can do everything. "staff" can only work with bookings.
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="admin", server_default="admin")
    # What kind of person this is (owner, manager, reception, waiter, kitchen, store). The owner has role "admin"; everyone else "staff".
    user_type: Mapped[str] = mapped_column(String(20), nullable=False, default=_type_for_role, server_default="owner")
    # The parts they may open (see app/core/permissions.py). Empty (None) on a staff account made before types existed.
    permissions: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    # Tokens issued before this moment are refused, so changing the password logs out other sessions.
    password_changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    @property
    def granted(self) -> list[str]:
        """Everything this login may open. The owner (role "admin") may open everything."""
        if self.role == "admin":
            return list(ALL_PERMISSIONS)
        if self.permissions is None:
            return list(LEGACY_STAFF_PERMISSIONS)
        return [p for p in ALL_PERMISSIONS if p in self.permissions]
