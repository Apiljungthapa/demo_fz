from datetime import date

from pydantic import BaseModel

from app.schemas.booking import BookingAdmin
from app.schemas.common import Money


class Summary(BaseModel):
    today: date
    arrivals_today: int
    departures_today: int
    in_house: int
    pending: int
    bookings_this_month: int
    bookings_last_month: int
    revenue_this_month: Money
    revenue_last_month: Money
    occupancy_next_30: float  # 0..100
    rooms_total: int
    upcoming_arrivals: list[BookingAdmin]
    recent_bookings: list[BookingAdmin]


class SeriesPoint(BaseModel):
    key: str  # ISO date (day) or YYYY-MM (month)
    label: str
    value: float


class NamedValue(BaseModel):
    key: str
    label: str
    value: float


class Charts(BaseModel):
    range: str
    bookings_over_time: list[SeriesPoint]
    revenue_over_time: list[SeriesPoint]
    by_room: list[NamedValue]
    by_status: list[NamedValue]
    occupancy_next_30: list[SeriesPoint]
