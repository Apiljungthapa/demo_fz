from typing import Annotated, Literal

from fastapi import APIRouter, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.api.deps import DB, permitted, page_params, pages_for
from app.core.config import settings
from app.models import ACTIVE_STATUSES, Booking, Room, RoomImage
from app.schemas.common import Page
from app.schemas.room import (
    ImageOrder,
    RoomAdmin,
    RoomCreate,
    RoomImageOut,
    RoomImageUpdate,
    RoomUpdate,
)
from app.services.images import delete_files, save_upload
from app.services.text import unique_room_slug

RoomsAdmin = permitted("rooms")

router = APIRouter(prefix="/rooms", tags=["admin: rooms"])

MAX_IMAGES_PER_ROOM = 30
MAX_FILES_PER_UPLOAD = 10

SORTS = {
    "sort_order": Room.sort_order,
    "name": func.lower(Room.name),
    "price": Room.price_per_night,
    "capacity": Room.capacity,
    "created_at": Room.created_at,
}


async def _upcoming_counts(db: DB, room_ids: list[int]) -> dict[int, int]:
    if not room_ids:
        return {}
    rows = await db.execute(
        select(Booking.room_id, func.count())
        .where(
            Booking.room_id.in_(room_ids),
            Booking.status.in_(ACTIVE_STATUSES),
            Booking.check_out > settings.today(),
        )
        .group_by(Booking.room_id)
    )
    return {room_id: count for room_id, count in rows}


def _to_admin(room: Room, upcoming: int = 0) -> RoomAdmin:
    out = RoomAdmin.model_validate(room)
    out.upcoming_bookings = upcoming
    return out


async def _get_room(db: DB, room_id: int) -> Room:
    room = (await db.scalars(select(Room).where(Room.id == room_id).options(selectinload(Room.images)))).one_or_none()
    if room is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Room not found.")
    return room


async def _check_name_free(db: DB, name: str, exclude_id: int | None = None) -> None:
    query = select(Room.id).where(func.lower(Room.name) == name.lower())
    if exclude_id is not None:
        query = query.where(Room.id != exclude_id)
    if await db.scalar(query) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"There is already a room called “{name}”.")


@router.get("", response_model=Page[RoomAdmin])
async def list_rooms(
    admin: RoomsAdmin,
    db: DB,
    q: Annotated[str | None, Query(max_length=80)] = None,
    state: Literal["all", "active", "hidden"] = "all",
    sort: Literal["sort_order", "name", "price", "capacity", "created_at"] = "sort_order",
    order: Literal["asc", "desc"] = "asc",
    page: int = 1,
    page_size: int = 25,
):
    page, page_size = page_params(page, page_size)
    query = select(Room)
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.where(or_(Room.name.ilike(term), Room.summary.ilike(term), Room.beds.ilike(term)))
    if state == "active":
        query = query.where(Room.is_active.is_(True))
    elif state == "hidden":
        query = query.where(Room.is_active.is_(False))

    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    column = SORTS[sort]
    query = query.order_by(column.desc() if order == "desc" else column.asc(), Room.id)
    rooms = (await db.scalars(
        query.options(selectinload(Room.images)).offset((page - 1) * page_size).limit(page_size)
    )).all()
    counts = await _upcoming_counts(db, [r.id for r in rooms])
    return Page[RoomAdmin](
        items=[_to_admin(r, counts.get(r.id, 0)) for r in rooms],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages_for(total, page_size),
    )


@router.post("", response_model=RoomAdmin, status_code=status.HTTP_201_CREATED)
async def create_room(data: RoomCreate, admin: RoomsAdmin, db: DB):
    await _check_name_free(db, data.name)
    values = data.model_dump(exclude={"slug"})
    values["kind"] = data.kind.value
    room = Room(**values, slug=await unique_room_slug(db, data.slug or data.name), images=[])
    db.add(room)
    await db.commit()
    return _to_admin(await _get_room(db, room.id))


@router.get("/{room_id}", response_model=RoomAdmin)
async def get_room(room_id: int, admin: RoomsAdmin, db: DB):
    room = await _get_room(db, room_id)
    return _to_admin(room, (await _upcoming_counts(db, [room.id])).get(room.id, 0))


@router.patch("/{room_id}", response_model=RoomAdmin)
async def update_room(room_id: int, data: RoomUpdate, admin: RoomsAdmin, db: DB):
    room = await _get_room(db, room_id)
    changes = data.model_dump(exclude_unset=True)
    for field in ("name", "price_per_night", "capacity", "quantity", "is_active", "kind", "sort_order", "amenities"):
        if field in changes and changes[field] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"{field.replace('_', ' ')} cannot be empty.")
    if "name" in changes:
        await _check_name_free(db, changes["name"], exclude_id=room.id)
    if changes.get("slug"):
        changes["slug"] = await unique_room_slug(db, changes["slug"], exclude_id=room.id)
    elif "slug" in changes:
        del changes["slug"]
    if "kind" in changes:
        changes["kind"] = changes["kind"].value if hasattr(changes["kind"], "value") else changes["kind"]
    for field, value in changes.items():
        setattr(room, field, value)
    await db.commit()
    return await get_room(room.id, admin, db)


@router.delete("/{room_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_room(room_id: int, admin: RoomsAdmin, db: DB):
    room = await _get_room(db, room_id)
    if await db.scalar(select(func.count()).where(Booking.room_id == room.id)):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="This room has bookings, so it cannot be deleted. Hide it instead to take it off the website.",
        )
    paths = [p for img in room.images for p in (img.file_path, img.thumb_path)]
    await db.delete(room)
    await db.commit()
    delete_files(*paths)


# ----- Photos ---------------------------------------------------------------


@router.post("/{room_id}/images", response_model=list[RoomImageOut], status_code=status.HTTP_201_CREATED)
async def upload_images(room_id: int, admin: RoomsAdmin, db: DB, files: Annotated[list[UploadFile], File()]):
    room = await _get_room(db, room_id)
    if not files:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Choose at least one photo.")
    if len(files) > MAX_FILES_PER_UPLOAD:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"Upload at most {MAX_FILES_PER_UPLOAD} photos at a time.")
    if len(room.images) + len(files) > MAX_IMAGES_PER_ROOM:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"A room can have at most {MAX_IMAGES_PER_ROOM} photos.")

    saved = []
    try:
        for upload in files:
            saved.append(await save_upload(upload, f"rooms/{room.id}"))
    except Exception:
        delete_files(*[p for s in saved for p in (s.file_path, s.thumb_path)])
        raise

    next_order = max((img.sort_order for img in room.images), default=-1) + 1
    created = []
    for i, s in enumerate(saved):
        img = RoomImage(
            room_id=room.id, file_path=s.file_path, thumb_path=s.thumb_path,
            width=s.width, height=s.height, sort_order=next_order + i, alt_text=room.name,
        )
        db.add(img)
        created.append(img)
    await db.commit()
    return created


async def _get_image(db: DB, room_id: int, image_id: int) -> RoomImage:
    img = await db.get(RoomImage, image_id)
    if img is None or img.room_id != room_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Photo not found.")
    return img


@router.patch("/{room_id}/images/{image_id}", response_model=RoomImageOut)
async def update_image(room_id: int, image_id: int, data: RoomImageUpdate, admin: RoomsAdmin, db: DB):
    img = await _get_image(db, room_id, image_id)
    if data.alt_text is not None:
        img.alt_text = data.alt_text
    await db.commit()
    return img


@router.put("/{room_id}/images/order", response_model=list[RoomImageOut])
async def reorder_images(room_id: int, data: ImageOrder, admin: RoomsAdmin, db: DB):
    """Save the photo order. The first photo is the cover shown on room cards."""
    room = await _get_room(db, room_id)
    by_id = {img.id: img for img in room.images}
    if set(data.image_ids) != set(by_id) or len(data.image_ids) != len(by_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Send every photo of this room exactly once.")
    for position, image_id in enumerate(data.image_ids):
        by_id[image_id].sort_order = position
    await db.commit()
    return sorted(by_id.values(), key=lambda i: i.sort_order)


@router.delete("/{room_id}/images/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_image(room_id: int, image_id: int, admin: RoomsAdmin, db: DB):
    img = await _get_image(db, room_id, image_id)
    paths = (img.file_path, img.thumb_path)
    await db.delete(img)
    await db.commit()
    delete_files(*paths)
