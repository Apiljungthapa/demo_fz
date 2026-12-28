from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.api.deps import DB, permitted
from app.core.config import settings
from app.models import Room, SeasonalRate
from app.schemas.room import PriceBulkUpdate, SeasonalRateIn, SeasonalRateOut
from app.services.nepali import bs_label

PricesAdmin = permitted("prices")

router = APIRouter(tags=["admin: prices"])


@router.put("/prices", status_code=status.HTTP_204_NO_CONTENT)
async def update_base_prices(data: PriceBulkUpdate, admin: PricesAdmin, db: DB):
    """Save the nightly base price of several rooms at once."""
    ids = [p.room_id for p in data.prices]
    rooms = {r.id: r for r in await db.scalars(select(Room).where(Room.id.in_(ids)))}
    missing = set(ids) - set(rooms)
    if missing:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="One of the rooms no longer exists. Reload the page.")
    for item in data.prices:
        rooms[item.room_id].price_per_night = item.price_per_night
    await db.commit()


async def _check_overlap(db: DB, data: SeasonalRateIn, exclude_id: int | None = None) -> None:
    query = select(SeasonalRate).where(
        SeasonalRate.room_id == data.room_id,
        SeasonalRate.start_date <= data.end_date,
        SeasonalRate.end_date >= data.start_date,
    )
    if exclude_id is not None:
        query = query.where(SeasonalRate.id != exclude_id)
    clash = (await db.scalars(query)).first()
    if clash:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f"These dates overlap “{clash.name}” ({bs_label(clash.start_date)} to {bs_label(clash.end_date)}) for the same room.",
        )


async def _require_room(db: DB, room_id: int) -> None:
    if await db.get(Room, room_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Room not found.")


@router.get("/rates", response_model=list[SeasonalRateOut])
async def list_rates(
    admin: PricesAdmin,
    db: DB,
    room_id: int | None = None,
    include_past: Annotated[bool, Query()] = False,
):
    query = select(SeasonalRate).options(joinedload(SeasonalRate.room)).order_by(SeasonalRate.start_date, SeasonalRate.id)
    if room_id is not None:
        query = query.where(SeasonalRate.room_id == room_id)
    if not include_past:
        query = query.where(SeasonalRate.end_date >= settings.today())
    return (await db.scalars(query)).all()


@router.post("/rates", response_model=SeasonalRateOut, status_code=status.HTTP_201_CREATED)
async def create_rate(data: SeasonalRateIn, admin: PricesAdmin, db: DB):
    await _require_room(db, data.room_id)
    await _check_overlap(db, data)
    rate = SeasonalRate(**data.model_dump())
    db.add(rate)
    await db.commit()
    await db.refresh(rate)
    return rate


@router.put("/rates/{rate_id}", response_model=SeasonalRateOut)
async def update_rate(rate_id: int, data: SeasonalRateIn, admin: PricesAdmin, db: DB):
    rate = await db.get(SeasonalRate, rate_id)
    if rate is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Seasonal price not found.")
    await _require_room(db, data.room_id)
    await _check_overlap(db, data, exclude_id=rate.id)
    for field, value in data.model_dump().items():
        setattr(rate, field, value)
    await db.commit()
    await db.refresh(rate)
    return rate


@router.delete("/rates/{rate_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rate(rate_id: int, admin: PricesAdmin, db: DB):
    rate = await db.get(SeasonalRate, rate_id)
    if rate is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Seasonal price not found.")
    await db.delete(rate)
    await db.commit()
