from typing import Literal

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import DB
from app.models import GalleryPhoto, Room, RoomImage
from app.schemas.common import media_url
from app.schemas.gallery import PublicPhoto

router = APIRouter(prefix="/gallery", tags=["gallery"])


@router.get("", response_model=list[PublicPhoto])
async def public_gallery(db: DB, category: Literal["all", "hotel", "restaurant", "rooms"] = "all"):
    """All photos for the website: the hotel's own gallery, then photos of each room that is on show."""
    photos: list[PublicPhoto] = []

    gallery_query = select(GalleryPhoto).order_by(GalleryPhoto.sort_order, GalleryPhoto.id)
    if category != "all":
        gallery_query = gallery_query.where(GalleryPhoto.category == category)
    for p in await db.scalars(gallery_query):
        photos.append(
            PublicPhoto(
                key=f"g{p.id}", url=media_url(p.file_path), thumb_url=media_url(p.thumb_path),
                caption=p.caption, category=p.category, width=p.width, height=p.height,
            )
        )

    if category in ("all", "rooms"):
        rows = await db.execute(
            select(RoomImage, Room.name, Room.slug)
            .join(Room, Room.id == RoomImage.room_id)
            .where(Room.is_active.is_(True))
            .order_by(Room.sort_order, Room.id, RoomImage.sort_order, RoomImage.id)
        )
        for img, room_name, room_slug in rows:
            photos.append(
                PublicPhoto(
                    key=f"r{img.id}", url=media_url(img.file_path), thumb_url=media_url(img.thumb_path),
                    caption=img.alt_text or room_name, category="rooms", width=img.width, height=img.height,
                    room_slug=room_slug,
                )
            )
    return photos
