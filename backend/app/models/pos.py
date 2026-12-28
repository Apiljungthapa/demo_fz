"""Tables of the front desk, restaurant POS, stock and payroll. They share the database, the login (`admin_users`),
the room kinds (`rooms`) and the menu (`menu_items`) with the website; nothing is stored twice."""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Double, ForeignKey, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.menu import MenuItem  # noqa: F401
from app.models.room import Room

from app.core.database import Base


class PosSetting(Base):
    __tablename__ = "pos_settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class Counter(Base):
    """Running bill numbers, one series per (prefix, fiscal year)."""
    __tablename__ = "pos_counters"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[int] = mapped_column(Integer, default=0)


# ---------------------------------------------------------------- rooms
class RoomCharge(Base):
    """Quick extra charges offered when adding to a room bill (Laundry, Extra bed...). Folio rows keep the text, so deleting is always safe."""
    __tablename__ = "room_charges"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    name_ne: Mapped[str] = mapped_column(String(80), default="")
    price: Mapped[float] = mapped_column(Double, default=0)  # usual price each, before tax


class RoomUnit(Base):
    """A numbered room (101, 102...). Its kind (Double, Suite...) is a row of `rooms`, the same list the website sells.

    The website books by kind and count (`Room.quantity`); the front desk gives each arriving guest a numbered room.
    """
    __tablename__ = "room_units"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(10), unique=True)
    room_type_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="RESTRICT"))
    floor: Mapped[int] = mapped_column(Integer, default=1)
    # available | occupied | cleaning | maintenance
    status: Mapped[str] = mapped_column(String(15), default="available")
    notes: Mapped[str] = mapped_column(String(200), default="")

    room_type: Mapped[Room] = relationship(lazy="joined", innerjoin=True)

    @property
    def type(self) -> str:
        return self.room_type.name

    @property
    def rate(self) -> float:
        return float(self.room_type.price_per_night)


class Stay(Base):
    __tablename__ = "stays"
    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("room_units.id"))
    guest_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(30), default="")
    address: Mapped[str] = mapped_column(String(200), default="")
    nationality: Mapped[str] = mapped_column(String(40), default="Nepali")
    id_type: Mapped[str] = mapped_column(String(30), default="")  # Citizenship / Passport / License / Voter
    id_number: Mapped[str] = mapped_column(String(50), default="")
    customer_pan: Mapped[str] = mapped_column(String(20), default="")  # for company bills
    adults: Mapped[int] = mapped_column(Integer, default=1)
    children: Mapped[int] = mapped_column(Integer, default=0)
    rate: Mapped[float] = mapped_column(Double, default=0)
    checkin_at: Mapped[datetime] = mapped_column(DateTime)
    expected_checkout: Mapped[datetime] = mapped_column(DateTime)
    checkout_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="in")  # in | out | cancelled
    discount: Mapped[float] = mapped_column(Double, default=0)
    notes: Mapped[str] = mapped_column(String(300), default="")
    # frozen at checkout
    bill_no: Mapped[str | None] = mapped_column(String(30), nullable=True)
    fiscal_year: Mapped[str | None] = mapped_column(String(10), nullable=True)
    nights: Mapped[int] = mapped_column(Integer, default=0)
    room_total: Mapped[float] = mapped_column(Double, default=0)  # taxed room+extras
    subtotal: Mapped[float] = mapped_column(Double, default=0)
    service_charge: Mapped[float] = mapped_column(Double, default=0)
    vat: Mapped[float] = mapped_column(Double, default=0)
    grand_total: Mapped[float] = mapped_column(Double, default=0)  # room_total + restaurant charged
    created_by: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True)
    # filled when a check-in made by mistake is cancelled (status 'cancelled'; checkout_at holds the cancel time)
    cancel_reason: Mapped[str] = mapped_column(String(200), default="", server_default="")
    cancelled_by: Mapped[str] = mapped_column(String(80), default="", server_default="")
    # a stay that is "cancelled" and has a bill number: its final bill was cancelled (checkout_at stays the check-out time)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

    # The website booking this stay came from, if any (a walk-in has none).
    booking_id: Mapped[int | None] = mapped_column(ForeignKey("bookings.id", ondelete="SET NULL"), nullable=True, unique=True)

    room: Mapped[RoomUnit] = relationship(lazy="joined")
    folio: Mapped[list["FolioItem"]] = relationship(cascade="all, delete-orphan", order_by="FolioItem.id")


class FolioItem(Base):
    """Extra charges on a guest's bill: laundry, extra bed, taxi, etc."""
    __tablename__ = "folio_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    stay_id: Mapped[int] = mapped_column(ForeignKey("stays.id"))
    description: Mapped[str] = mapped_column(String(120))
    qty: Mapped[float] = mapped_column(Double, default=1)
    price: Mapped[float] = mapped_column(Double, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime)


# ---------------------------------------------------------------- menu & POS
class Recipe(Base):
    """Which stock items (and how much) one portion of a menu item consumes."""
    __tablename__ = "recipes"
    id: Mapped[int] = mapped_column(primary_key=True)
    menu_item_id: Mapped[int] = mapped_column(ForeignKey("menu_items.id", ondelete="CASCADE"))
    inv_item_id: Mapped[int] = mapped_column(ForeignKey("inv_items.id"))
    qty: Mapped[float] = mapped_column(Double)
    inv_item: Mapped["InvItem"] = relationship(lazy="joined")


class Outlet(Base):
    """A restaurant or cafe of the hotel. It has its own name on its bills, but sells under the hotel's PAN and bill numbers."""
    __tablename__ = "outlets"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    name_ne: Mapped[str] = mapped_column(String(120), default="")


class DiningTable(Base):
    __tablename__ = "dining_tables"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(20), unique=True)
    seats: Mapped[int] = mapped_column(Integer, default=4)
    outlet_id: Mapped[int | None] = mapped_column(ForeignKey("outlets.id", ondelete="SET NULL"), nullable=True)  # empty = the hotel itself
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    table_id: Mapped[int | None] = mapped_column(ForeignKey("dining_tables.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(10), default="dine")  # dine | takeaway
    outlet_id: Mapped[int | None] = mapped_column(ForeignKey("outlets.id", ondelete="SET NULL"), nullable=True)
    outlet_name: Mapped[str] = mapped_column(String(100), default="")  # as printed on the bill; kept when the outlet is renamed or deleted
    stay_id: Mapped[int | None] = mapped_column(ForeignKey("stays.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | paid | charged | void
    customer: Mapped[str] = mapped_column(String(100), default="")
    customer_pan: Mapped[str] = mapped_column(String(20), default="")
    note: Mapped[str] = mapped_column(String(200), default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    subtotal: Mapped[float] = mapped_column(Double, default=0)
    discount: Mapped[float] = mapped_column(Double, default=0)
    service_charge: Mapped[float] = mapped_column(Double, default=0)
    vat: Mapped[float] = mapped_column(Double, default=0)
    total: Mapped[float] = mapped_column(Double, default=0)
    bill_no: Mapped[str | None] = mapped_column(String(30), nullable=True)
    fiscal_year: Mapped[str | None] = mapped_column(String(10), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # waits for the admin: nothing on it may change

    table: Mapped[DiningTable | None] = relationship()
    items: Mapped[list["OrderItem"]] = relationship(cascade="all, delete-orphan", order_by="OrderItem.id")
    kots: Mapped[list["Kot"]] = relationship(cascade="all, delete-orphan", order_by="Kot.id", back_populates="order")


class OrderItem(Base):
    __tablename__ = "order_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"))
    menu_item_id: Mapped[int | None] = mapped_column(ForeignKey("menu_items.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(100))
    name_ne: Mapped[str] = mapped_column(String(100), default="")
    price: Mapped[float] = mapped_column(Double)
    qty: Mapped[int] = mapped_column(Integer, default=1)
    note: Mapped[str] = mapped_column(String(120), default="")
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False)
    kot_qty: Mapped[int] = mapped_column(Integer, default=0)  # how many the kitchen was told to make


class Kot(Base):
    """A kitchen order ticket: what a bill sent to the kitchen in one go (app/pos/services/kitchen.py)."""
    __tablename__ = "kots"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)  # starts at 1 every day
    status: Mapped[str] = mapped_column(String(10), default="new")  # new | cooking | ready | served | cancelled | printed (no kitchen screen)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    cooking_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # empty when that step was skipped
    ready_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    served_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    order: Mapped[Order] = relationship(back_populates="kots")
    lines: Mapped[list["KotLine"]] = relationship(cascade="all, delete-orphan", order_by="KotLine.id")


class KotLine(Base):
    __tablename__ = "kot_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    kot_id: Mapped[int] = mapped_column(ForeignKey("kots.id", ondelete="CASCADE"))
    order_item_id: Mapped[int] = mapped_column(ForeignKey("order_items.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(100))
    name_ne: Mapped[str] = mapped_column(String(100), default="")
    qty: Mapped[int] = mapped_column(Integer)
    cancelled_qty: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str] = mapped_column(String(120), default="")


class PosPayment(Base):
    __tablename__ = "pos_payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    ref_type: Mapped[str] = mapped_column(String(10))  # order | stay
    ref_id: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(10), default="payment")  # payment | advance | refund (a minus amount)
    method: Mapped[str] = mapped_column(String(10))  # cash | fonepay | esewa | khalti | other
    amount: Mapped[float] = mapped_column(Double)
    reference: Mapped[str] = mapped_column(String(60), default="")  # for "other": where the money came from
    created_at: Mapped[datetime] = mapped_column(DateTime)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True)


class BillCancel(Base):
    """A bill someone wants cancelled, and the admin's answer (app/pos/services/cancel.py). Kept for ever."""
    __tablename__ = "bill_cancels"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # order | stay
    ref_id: Mapped[int] = mapped_column(Integer, index=True)
    bill_no: Mapped[str | None] = mapped_column(String(30), nullable=True)  # none: the bill was still open
    with_bill: Mapped[str | None] = mapped_column(String(30), nullable=True)  # the room bill this restaurant bill was cancelled with
    label: Mapped[str] = mapped_column(String(160), default="")
    amount: Mapped[float] = mapped_column(Double, default=0)
    refund: Mapped[float] = mapped_column(Double, default=0)
    restocked: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)  # pending | approved | rejected | withdrawn
    requested_by: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True)
    requested_name: Mapped[str] = mapped_column(String(120), default="")
    requested_at: Mapped[datetime] = mapped_column(DateTime)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True)
    decided_name: Mapped[str] = mapped_column(String(120), default="")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    decision_note: Mapped[str] = mapped_column(String(200), default="")


# ---------------------------------------------------------------- inventory
class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(30), default="")
    address: Mapped[str] = mapped_column(String(150), default="")
    pan: Mapped[str] = mapped_column(String(20), default="")


class StockCategory(Base):
    """Managed list of stock categories (Food, Drinks, Housekeeping...)."""
    __tablename__ = "stock_categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(30), unique=True)
    name_ne: Mapped[str] = mapped_column(String(30), default="")


class Unit(Base):
    """Managed list of measuring units (kg, ltr, pcs...)."""
    __tablename__ = "units"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(15), unique=True)
    name_ne: Mapped[str] = mapped_column(String(30), default="")


class InvItem(Base):
    __tablename__ = "inv_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    name_ne: Mapped[str] = mapped_column(String(100), default="")
    category: Mapped[str] = mapped_column(String(30), default="Food")  # Food | Drinks | Housekeeping | Other
    unit: Mapped[str] = mapped_column(String(15), default="pcs")
    stock: Mapped[float] = mapped_column(Double, default=0)
    reorder_level: Mapped[float] = mapped_column(Double, default=0)
    cost: Mapped[float] = mapped_column(Double, default=0)  # latest cost per unit
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class StockMove(Base):
    __tablename__ = "stock_moves"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inv_items.id"))
    kind: Mapped[str] = mapped_column(String(10))  # purchase | sale | use | adjust | waste | return | opening
    qty: Mapped[float] = mapped_column(Double)  # signed: + in, - out
    unit_cost: Mapped[float] = mapped_column(Double, default=0)
    ref: Mapped[str] = mapped_column(String(40), default="")
    note: Mapped[str] = mapped_column(String(200), default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    item: Mapped[InvItem] = relationship()


class Purchase(Base):
    __tablename__ = "purchases"
    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    invoice_no: Mapped[str] = mapped_column(String(40), default="")
    total: Mapped[float] = mapped_column(Double, default=0)
    paid: Mapped[float] = mapped_column(Double, default=0)
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True)
    supplier: Mapped[Supplier | None] = relationship()
    lines: Mapped[list["PurchaseLine"]] = relationship(cascade="all, delete-orphan")


class PurchaseLine(Base):
    __tablename__ = "purchase_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id"))
    item_id: Mapped[int] = mapped_column(ForeignKey("inv_items.id"))
    qty: Mapped[float] = mapped_column(Double)
    unit_cost: Mapped[float] = mapped_column(Double)
    item: Mapped[InvItem] = relationship()


# ---------------------------------------------------------------- payroll (separate dashboard at /payroll)
class PayProfile(Base):
    """A calculation method with its own rules: 'salary' (Salary sheet) or '8384' (8384 sheet). Never mixed."""
    __tablename__ = "pay_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    kind: Mapped[str] = mapped_column(String(10))  # salary | 8384 (picks the calculation sequence)
    name: Mapped[str] = mapped_column(String(80))
    fiscal_year: Mapped[str] = mapped_column(String(10), default="")  # the Nepal fiscal year these rules belong to
    note: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    params: Mapped[list["PayParam"]] = relationship(cascade="all, delete-orphan", order_by="PayParam.id")
    slabs: Mapped[list["PaySlab"]] = relationship(cascade="all, delete-orphan", order_by="PaySlab.seq")


class PayParam(Base):
    """One configurable number (PF %, deduction cap, credit %...). Nothing is hard-coded in the calculation."""
    __tablename__ = "pay_params"
    __table_args__ = (UniqueConstraint("profile_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("pay_profiles.id"))
    key: Mapped[str] = mapped_column(String(40))
    value: Mapped[float] = mapped_column(Double, default=0)
    label: Mapped[str] = mapped_column(String(100), default="")
    unit: Mapped[str] = mapped_column(String(6), default="")  # % | Rs | x | ""
    note: Mapped[str] = mapped_column(String(300), default="")


class PaySlab(Base):
    __tablename__ = "pay_slabs"
    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("pay_profiles.id"))
    grp: Mapped[str] = mapped_column(String(10), default="all")  # single | couple | all
    seq: Mapped[int] = mapped_column(Integer, default=0)
    width: Mapped[float | None] = mapped_column(Double, nullable=True)  # size of this band; empty = "and above"
    rate: Mapped[float] = mapped_column(Double, default=0)  # percent
    label: Mapped[str] = mapped_column(String(30), default="")


class PayComponent(Base):
    """Salary parts the admin can switch on/off or add (allowance types). Off = hidden everywhere and counted as zero."""
    __tablename__ = "pay_components"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    name_ne: Mapped[str] = mapped_column(String(80), default="")
    grp: Mapped[str] = mapped_column(String(12))  # earning | contribution | deduction | rule
    period: Mapped[str] = mapped_column(String(8), default="annual")  # monthly | annual | calc (calculated, not entered)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sort: Mapped[int] = mapped_column(Integer, default=100)
    note: Mapped[str] = mapped_column(String(300), default="")


class PayEmployee(Base):
    __tablename__ = "pay_employees"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    name_ne: Mapped[str] = mapped_column(String(100), default="")
    user_id: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True)  # login of this person, if any
    # The person's number on the fingerprint devices (BiometricUser.device_uid). Their attendance is read from it.
    biometric_uid: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)
    designation: Mapped[str] = mapped_column(String(60), default="")
    profile_code: Mapped[str] = mapped_column(String(20), default="8384")
    tax_status: Mapped[str] = mapped_column(String(8), default="single")  # single | couple (Salary profile)
    gender: Mapped[str] = mapped_column(String(1), default="M")  # M | F (8384 profile: female credit)
    ssf_member: Mapped[bool] = mapped_column(Boolean, default=False)  # contributes to Social Security Fund -> 1% SST waived
    track_attendance: Mapped[bool] = mapped_column(Boolean, default=True)  # pay follows check-in/out records
    monthly_salary: Mapped[float] = mapped_column(Double, default=0)
    required_daily_hours: Mapped[float] = mapped_column(Double, default=6)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str] = mapped_column(String(200), default="")


class PayAmount(Base):
    """One salary input of one employee, as typed for that component's period (monthly or annual)."""
    __tablename__ = "pay_amounts"
    __table_args__ = (UniqueConstraint("employee_id", "component_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("pay_employees.id"))
    component_id: Mapped[int] = mapped_column(ForeignKey("pay_components.id"))
    amount: Mapped[float] = mapped_column(Double, default=0)
    source: Mapped[str] = mapped_column(String(10), default="manual")  # manual | import
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PaySalaryHistory(Base):
    __tablename__ = "pay_salary_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("pay_employees.id"))
    effective_date: Mapped[date] = mapped_column(Date)
    monthly_salary: Mapped[float] = mapped_column(Double)
    required_daily_hours: Mapped[float] = mapped_column(Double)


class PayBatch(Base):
    """One CSV upload (attendance or salary inputs) so it can be traced and undone."""
    __tablename__ = "pay_batches"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))  # attendance | employees
    filename: Mapped[str] = mapped_column(String(120), default="")
    rows_ok: Mapped[int] = mapped_column(Integer, default=0)
    rows_bad: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class PayAttendance(Base):
    """Check-in / check-out of one employee on one day (imported from CSV or typed)."""
    __tablename__ = "pay_attendance"
    __table_args__ = (UniqueConstraint("employee_id", "work_date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("pay_employees.id"))
    work_date: Mapped[date] = mapped_column(Date)
    check_in: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    check_out: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    hours: Mapped[float] = mapped_column(Double, default=0)
    source: Mapped[str] = mapped_column(String(10), default="csv")  # csv | manual
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("pay_batches.id"), nullable=True)


class PaySetting(Base):
    __tablename__ = "pay_settings"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(String(100), default="")


class PayRun(Base):
    """A monthly payroll. Keeps a copy of the rules used, so an old month can always be reproduced."""
    __tablename__ = "pay_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    fiscal_year: Mapped[str] = mapped_column(String(10), default="")
    label: Mapped[str] = mapped_column(String(40))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(8), default="draft")  # draft | final
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    totals_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True)
    lines: Mapped[list["PayRunLine"]] = relationship(cascade="all, delete-orphan", order_by="PayRunLine.id")


class PayRunLine(Base):
    __tablename__ = "pay_run_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("pay_runs.id"))
    employee_id: Mapped[int] = mapped_column(Integer)
    employee_name: Mapped[str] = mapped_column(String(100), default="")
    profile_code: Mapped[str] = mapped_column(String(20), default="")
    gross: Mapped[float] = mapped_column(Double, default=0)  # monthly pay before deductions, after absence
    employee_pf: Mapped[float] = mapped_column(Double, default=0)
    tax: Mapped[float] = mapped_column(Double, default=0)
    net: Mapped[float] = mapped_column(Double, default=0)
    detail_json: Mapped[str] = mapped_column(Text, default="{}")  # attendance, split and the full tax breakdown
