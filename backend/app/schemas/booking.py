import re
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models import BookingStatus
from app.schemas.common import Money, ORMModel, Str

GuestTitle = Literal["Mr", "Mrs", "Ms", "Miss", "Dr", "Mx"]

PHONE_RE = re.compile(r"^\+?[0-9][0-9 ()\-.]{5,24}$")


class BookingCreate(BaseModel):
    room_id: int
    check_in: date
    check_out: date
    guests: Annotated[int, Field(ge=1, le=20)]
    title: GuestTitle
    first_name: Annotated[Str, Field(min_length=1, max_length=80)]
    last_name: Annotated[Str, Field(min_length=1, max_length=80)]
    email: EmailStr
    phone: Annotated[Str, Field(min_length=6, max_length=32)]
    special_requests: Annotated[Str, Field(max_length=1000)] = ""
    # When the guest expects to arrive, "HH:MM" (optional).
    arrival_time: Annotated[str, Field(max_length=5)] = ""
    # Hidden form field. People never fill it in; spam bots usually do.
    website: str = ""

    @field_validator("phone")
    @classmethod
    def check_phone(cls, value: str) -> str:
        digits = re.sub(r"\D", "", value)
        if not PHONE_RE.match(value) or not 7 <= len(digits) <= 15:
            raise ValueError("Enter a phone number with 7 to 15 digits, for example +91 98765 43210")
        return value

    @field_validator("email")
    @classmethod
    def lower_email(cls, value: str) -> str:
        return value.lower()

    @field_validator("arrival_time")
    @classmethod
    def check_arrival(cls, value: str) -> str:
        value = value.strip()
        if value and not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", value):
            raise ValueError("Choose an arrival time like 15:30")
        return value


class BookingRoom(ORMModel):
    id: int
    name: str
    slug: str
    kind: str


class NightPriceOut(BaseModel):
    date: date
    price: float


class BookingPublic(ORMModel):
    reference: str
    status: str
    room: BookingRoom
    check_in: date
    check_out: date
    nights: int
    guests: int
    title: str
    first_name: str
    last_name: str
    email: str
    phone: str
    special_requests: str
    arrival_time: str = ""
    total_amount: Money
    price_breakdown: list[NightPriceOut]
    payment_method: str
    payment_status: str
    paid_at: datetime | None = None
    created_at: datetime


class BookingAdmin(BookingPublic):
    id: int
    source: str
    admin_notes: str
    status_note: str = ""
    # A leaving time agreed with the guest ("15:00"), or "" for the hotel's usual check-out time.
    departure_time: str = ""
    # The numbered room given to the guest (in advance or at check-in), if any.
    unit_id: int | None = None
    unit_number: str | None = None
    updated_at: datetime
    allowed_statuses: list[str] = []


class BookingUpdate(BaseModel):
    status: BookingStatus | None = None
    admin_notes: Annotated[Str, Field(max_length=4000)] | None = None
    # Why it is cancelled or marked as a no-show (kept on the booking).
    reason: Annotated[Str, Field(max_length=200)] | None = None


class BookingPage(BaseModel):
    items: list[BookingAdmin]
    total: int
    page: int
    page_size: int
    pages: int
    status_counts: dict[str, int]


class AdminPaymentUpdate(BaseModel):
    paid: bool
