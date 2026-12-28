from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, Numeric, String, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin


class MenuCategory(TimestampMixin, Base):
    """A section of the restaurant menu, such as Breakfast."""

    __tablename__ = "menu_categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(80), nullable=False)
    note: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    items: Mapped[list["MenuItem"]] = relationship(
        back_populates="category",
        cascade="all, delete-orphan",
        order_by="(MenuItem.sort_order, MenuItem.id)",
        lazy="selectin",
    )


class MenuItem(TimestampMixin, Base):
    __tablename__ = "menu_items"
    __table_args__ = (CheckConstraint("price >= 0", name="price_not_negative"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("menu_categories.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    # Optional photo of the dish. Empty strings mean "no photo".
    image_path: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    thumb_path: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Restaurant POS: Nepali name for the staff screens.
    name_ne: Mapped[str] = mapped_column(String(100), nullable=False, default="", server_default="")

    category: Mapped[MenuCategory] = relationship(back_populates="items")
    # Stock used by one portion. The database removes these rows when the dish is deleted.
    recipe: Mapped[list["Recipe"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)
