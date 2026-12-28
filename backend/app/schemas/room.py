from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, Field, computed_field, field_validator, model_validator

from app.models import RoomKind
from app.schemas.common import Money, MoneyIn, ORMModel, Str, media_url


class RoomImageOut(ORMModel):
    id: int
    file_path: str = Field(exclude=True)
    thumb_path: str = Field(exclude=True)
    alt_text: str
    width: int
    height: int
    sort_order: int

    @computed_field
    @property
    def url(self) -> str:
        return media_url(self.file_path)

    @computed_field
    @property
    def thumb_url(self) -> str:
        return media_url(self.thumb_path)


class RoomImageUpdate(BaseModel):
    alt_text: Annotated[Str, Field(max_length=160)] | None = None


class ImageOrder(BaseModel):
    image_ids: list[int] = Field(min_length=1, max_length=200)


class Availability(BaseModel):
    check_in: date
    check_out: date
    nights: int
    available: bool
    units_left: int
    total_price: Money
    average_per_night: Money
    # Names of the seasonal prices that apply to some of these nights, and the cost of the same stay at the usual price
    offers: list[str] = []
    regular_total: Money | None = None
    # When the room is full on some of these nights: which nights, and the first stay of the same length (on or after
    # the asked check-in) that is free on every night, if there is one in the next months.
    full_nights: list[date] = []
    next_check_in: date | None = None
    next_check_out: date | None = None


class RoomOffer(BaseModel):
    """A seasonal price the website announces: its name, its dates (both nights included) and its nightly price."""

    name: str
    start_date: date
    end_date: date
    price_per_night: Money


class RoomPublic(ORMModel):
    id: int
    name: str
    slug: str
    kind: str
    summary: str
    description: str
    price_per_night: Money
    capacity: int
    beds: str
    size_sqm: int | None
    amenities: list[str]
    images: list[RoomImageOut]
    availability: Availability | None = None
    offers: list[RoomOffer] = []


class RoomAdmin(RoomPublic):
    quantity: int
    is_active: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime
    upcoming_bookings: int = 0


Amenity = Annotated[Str, Field(min_length=1, max_length=60)]


def dedupe_amenities(value: list[str] | None) -> list[str] | None:
    """Drop repeated amenities (ignoring case), keeping the first spelling."""
    if value is None:
        return None
    seen: dict[str, str] = {}
    for item in value:
        seen.setdefault(item.lower(), item)
    return list(seen.values())


class RoomBase(BaseModel):
    name: Annotated[Str, Field(min_length=2, max_length=80)]
    kind: RoomKind = RoomKind.other
    summary: Annotated[Str, Field(max_length=200)] = ""
    description: Annotated[Str, Field(max_length=4000)] = ""
    price_per_night: MoneyIn
    capacity: Annotated[int, Field(ge=1, le=20)]
    beds: Annotated[Str, Field(max_length=120)] = ""
    size_sqm: Annotated[int, Field(ge=1, le=1000)] | None = None
    amenities: Annotated[list[Amenity], Field(max_length=30)] = []
    quantity: Annotated[int, Field(ge=1, le=500)] = 1
    is_active: bool = True
    sort_order: Annotated[int, Field(ge=0, le=10_000)] = 0

    @field_validator("amenities")
    @classmethod
    def unique_amenities(cls, value: list[str]) -> list[str]:
        return dedupe_amenities(value) or []


class RoomCreate(RoomBase):
    slug: Annotated[Str, Field(max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")] | None = None


class RoomUpdate(BaseModel):
    name: Annotated[Str, Field(min_length=2, max_length=80)] | None = None
    slug: Annotated[Str, Field(max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")] | None = None
    kind: RoomKind | None = None
    summary: Annotated[Str, Field(max_length=200)] | None = None
    description: Annotated[Str, Field(max_length=4000)] | None = None
    price_per_night: MoneyIn | None = None
    capacity: Annotated[int, Field(ge=1, le=20)] | None = None
    beds: Annotated[Str, Field(max_length=120)] | None = None
    size_sqm: Annotated[int, Field(ge=1, le=1000)] | None = None
    amenities: Annotated[list[Amenity], Field(max_length=30)] | None = None
    quantity: Annotated[int, Field(ge=1, le=500)] | None = None
    is_active: bool | None = None
    sort_order: Annotated[int, Field(ge=0, le=10_000)] | None = None

    @field_validator("amenities")
    @classmethod
    def unique_amenities(cls, value: list[str] | None) -> list[str] | None:
        return dedupe_amenities(value)


class PriceItem(BaseModel):
    room_id: int
    price_per_night: MoneyIn


class PriceBulkUpdate(BaseModel):
    prices: list[PriceItem] = Field(min_length=1, max_length=500)


class SeasonalRateOut(ORMModel):
    id: int
    room_id: int
    room_name: str
    name: str
    start_date: date
    end_date: date
    price_per_night: Money
    created_at: datetime


class SeasonalRateIn(BaseModel):
    room_id: int
    name: Annotated[Str, Field(min_length=2, max_length=80)]
    start_date: date
    end_date: date
    price_per_night: MoneyIn

    @model_validator(mode="after")
    def check_dates(self) -> "SeasonalRateIn":
        if self.end_date < self.start_date:
            raise ValueError("The end date must be on or after the start date")
        if (self.end_date - self.start_date).days > 366:
            raise ValueError("A seasonal price can cover at most one year")
        return self


class NightPrice(BaseModel):
    date: date
    price: Money
    offer: str | None = None  # the seasonal price that sets this night, if any


class Quote(BaseModel):
    room_id: int
    check_in: date
    check_out: date
    nights: int
    guests: int
    available: bool
    units_left: int
    message: str | None = None
    nightly: list[NightPrice]
    total: Money
    # When the room is full on some of these nights: which nights, and the first stay of the same length (on or after
    # the asked check-in) that is free on every night, if there is one in the next months.
    full_nights: list[date] = []
    next_check_in: date | None = None
    next_check_out: date | None = None
