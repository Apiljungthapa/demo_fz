from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import UTCDateTime, utcnow


class GalleryCategory(StrEnum):
    hotel = "hotel"
    restaurant = "restaurant"
    rooms = "rooms"


class GalleryPhoto(Base):
    """Photos of the hotel itself. Room photos live with each room."""

    __tablename__ = "gallery_photos"
    __table_args__ = (
        CheckConstraint(f"category IN ({', '.join(repr(c.value) for c in GalleryCategory)})", name="category_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    file_path: Mapped[str] = mapped_column(String(255), nullable=False)
    thumb_path: Mapped[str] = mapped_column(String(255), nullable=False)
    caption: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    category: Mapped[str] = mapped_column(String(20), nullable=False, default=GalleryCategory.hotel.value)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
