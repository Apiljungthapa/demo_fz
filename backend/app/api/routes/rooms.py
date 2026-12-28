from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DB
from app.core.config import settings
from app.models import Room, SeasonalRate
from app.schemas.room import Availability, NightPrice, Quote, RoomOffer, RoomPublic
from app.services.stay import FreeAgain, free_again, quote_rooms, stay_problem

router = APIRouter(prefix="/rooms", tags=["rooms"])

RoomSort = Literal["recommended", "price_asc", "price_desc", "capacity_desc"]


# A seasonal price is announced from this many days before it starts (until its last night).
OFFER_ANNOUNCE_DAYS = 60


async def _offers(db: DB, rooms: list[Room]) -> dict[int, list[RoomOffer]]:
    """The seasonal prices that are running now or start soon, for each room, so the website can announce them."""
    if not rooms:
        return {}
    rates = (await db.scalars(
        select(SeasonalRate)
        .where(
            SeasonalRate.room_id.in_([r.id for r in rooms]),
            SeasonalRate.end_date >= settings.today(),
            SeasonalRate.start_date <= settings.today() + timedelta(days=OFFER_ANNOUNCE_DAYS),
        )
        .order_by(SeasonalRate.start_date, SeasonalRate.id)
    )).all()
    out: dict[int, list[RoomOffer]] = {r.id: [] for r in rooms}
    for rate in rates:
        out[rate.room_id].append(RoomOffer(name=rate.name, start_date=rate.start_date, end_date=rate.end_date, price_per_night=rate.price_per_night))
    return out


def _with_availability(room: Room, quote, check_in: date, check_out: date, offers: list[RoomOffer],
                       again: FreeAgain | None = None) -> RoomPublic:
    out = RoomPublic.model_validate(room)
    out.offers = offers
    out.availability = Availability(
        full_nights=again.full_nights if again else [],
        next_check_in=again.next_check_in if again else None,
        next_check_out=again.next_check_out if again else None,
        check_in=check_in,
        check_out=check_out,
        nights=len(quote.nights),
        available=quote.available,
        units_left=quote.units_left,
        total_price=quote.total,
        average_per_night=quote.average,
        offers=list(dict.fromkeys(quote.offers.values())),
        regular_total=quote.regular_total,
    )
    return out


@router.get("", response_model=list[RoomPublic])
async def list_rooms(
    db: DB,
    check_in: date | None = None,
    check_out: date | None = None,
    guests: Annotated[int | None, Query(ge=1, le=20)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0)] = None,
    available_only: bool = False,
    sort: RoomSort = "recommended",
):
    """Rooms shown on the website. With dates, each room also carries its availability and price for the stay."""
    query = select(Room).where(Room.is_active.is_(True)).options(selectinload(Room.images))
    if guests:
        query = query.where(Room.capacity >= guests)
    rooms = list((await db.scalars(query.order_by(Room.sort_order, Room.id))).all())
    offers = await _offers(db, rooms)

    if (check_in is None) != (check_out is None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Choose both a check-in and a check-out date.")

    if check_in and check_out:
        problem = stay_problem(check_in, check_out)
        if problem:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=problem)
        quotes = await quote_rooms(db, rooms, check_in, check_out)
        again = await free_again(db, [r for r in rooms if not quotes[r.id].available], check_in, check_out)
        results = [_with_availability(r, quotes[r.id], check_in, check_out, offers[r.id], again.get(r.id)) for r in rooms]
        if available_only:
            results = [r for r in results if r.availability and r.availability.available]
    else:
        results = []
        for r in rooms:
            item = RoomPublic.model_validate(r)
            item.offers = offers[r.id]
            results.append(item)

    def price(r: RoomPublic) -> Decimal:
        return r.availability.average_per_night if r.availability else r.price_per_night

    if max_price is not None:
        results = [r for r in results if price(r) <= max_price]
    if sort == "price_asc":
        results.sort(key=price)
    elif sort == "price_desc":
        results.sort(key=price, reverse=True)
    elif sort == "capacity_desc":
        results.sort(key=lambda r: (-r.capacity, price(r)))
    return results


@router.get("/{slug}", response_model=RoomPublic)
async def get_room(slug: str, db: DB):
    room = (await db.scalars(
        select(Room).where(Room.slug == slug, Room.is_active.is_(True)).options(selectinload(Room.images))
    )).one_or_none()
    if room is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="We could not find that room.")
    out = RoomPublic.model_validate(room)
    out.offers = (await _offers(db, [room]))[room.id]
    return out


@router.get("/{room_id}/quote", response_model=Quote)
async def quote(
    room_id: int,
    db: DB,
    check_in: date,
    check_out: date,
    guests: Annotated[int, Query(ge=1, le=20)] = 1,
):
    """Price and availability of one room for a stay. Used live on the booking form."""
    room = await db.get(Room, room_id)
    if room is None or not room.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="We could not find that room.")

    problem = stay_problem(check_in, check_out)
    if problem:
        return Quote(
            room_id=room.id, check_in=check_in, check_out=check_out, nights=0, guests=guests,
            available=False, units_left=0, message=problem, nightly=[], total=Decimal("0"),
        )

    q = (await quote_rooms(db, [room], check_in, check_out))[room.id]
    message = None
    available = q.available
    again = None
    if not q.available:
        again = (await free_again(db, [room], check_in, check_out))[room.id]
    if guests > room.capacity:
        available = False
        message = f"The {room.name} sleeps up to {room.capacity}. Please choose a larger room."
    elif again:
        message = again.message()
    return Quote(
        full_nights=again.full_nights if again else [],
        next_check_in=again.next_check_in if again else None,
        next_check_out=again.next_check_out if again else None,
        room_id=room.id,
        check_in=check_in,
        check_out=check_out,
        nights=len(q.nights),
        guests=guests,
        available=available,
        units_left=q.units_left,
        message=message,
        nightly=[NightPrice(date=d, price=p, offer=q.offers.get(d)) for d, p in q.nights],
        total=q.total,
    )
