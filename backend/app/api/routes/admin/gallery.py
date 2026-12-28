from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from sqlalchemy import func, select

from app.api.deps import DB, permitted
from app.models import GalleryCategory, GalleryPhoto
from app.schemas.gallery import GalleryOrder, GalleryPhotoOut, GalleryPhotoUpdate
from app.services.images import delete_files, save_upload

GalleryAdmin = permitted("gallery")

router = APIRouter(prefix="/gallery", tags=["admin: gallery"])

MAX_FILES_PER_UPLOAD = 10
MAX_PHOTOS = 300


@router.get("", response_model=list[GalleryPhotoOut])
async def list_photos(admin: GalleryAdmin, db: DB, category: GalleryCategory | None = None):
    query = select(GalleryPhoto).order_by(GalleryPhoto.sort_order, GalleryPhoto.id)
    if category:
        query = query.where(GalleryPhoto.category == category.value)
    return (await db.scalars(query)).all()


@router.post("", response_model=list[GalleryPhotoOut], status_code=status.HTTP_201_CREATED)
async def upload_photos(
    admin: GalleryAdmin,
    db: DB,
    files: Annotated[list[UploadFile], File()],
    category: Annotated[GalleryCategory, Form()] = GalleryCategory.hotel,
    caption: Annotated[str, Form(max_length=120)] = "",
):
    if not files:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Choose at least one photo.")
    if len(files) > MAX_FILES_PER_UPLOAD:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"Upload at most {MAX_FILES_PER_UPLOAD} photos at a time.")
    count = await db.scalar(select(func.count()).select_from(GalleryPhoto)) or 0
    if count + len(files) > MAX_PHOTOS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"The gallery can hold at most {MAX_PHOTOS} photos.")

    saved = []
    try:
        for upload in files:
            saved.append(await save_upload(upload, "gallery"))
    except Exception:
        delete_files(*[p for s in saved for p in (s.file_path, s.thumb_path)])
        raise

    next_order = (await db.scalar(select(func.max(GalleryPhoto.sort_order))) or 0) + 1
    created = []
    for i, s in enumerate(saved):
        photo = GalleryPhoto(
            file_path=s.file_path, thumb_path=s.thumb_path, width=s.width, height=s.height,
            caption=caption.strip(), category=category.value, sort_order=next_order + i,
        )
        db.add(photo)
        created.append(photo)
    await db.commit()
    return created


@router.put("/order", response_model=list[GalleryPhotoOut])
async def reorder_photos(data: GalleryOrder, admin: GalleryAdmin, db: DB):
    photos = {p.id: p for p in await db.scalars(select(GalleryPhoto).where(GalleryPhoto.id.in_(data.photo_ids)))}
    if len(photos) != len(set(data.photo_ids)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Some photos no longer exist. Reload the page.")
    for position, photo_id in enumerate(data.photo_ids):
        photos[photo_id].sort_order = position
    await db.commit()
    return (await db.scalars(select(GalleryPhoto).order_by(GalleryPhoto.sort_order, GalleryPhoto.id))).all()


async def _get(db: DB, photo_id: int) -> GalleryPhoto:
    photo = await db.get(GalleryPhoto, photo_id)
    if photo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Photo not found.")
    return photo


@router.patch("/{photo_id}", response_model=GalleryPhotoOut)
async def update_photo(photo_id: int, data: GalleryPhotoUpdate, admin: GalleryAdmin, db: DB):
    photo = await _get(db, photo_id)
    if data.caption is not None:
        photo.caption = data.caption
    if data.category is not None:
        photo.category = data.category.value
    await db.commit()
    return photo


@router.delete("/{photo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_photo(photo_id: int, admin: GalleryAdmin, db: DB):
    photo = await _get(db, photo_id)
    paths = (photo.file_path, photo.thumb_path)
    await db.delete(photo)
    await db.commit()
    delete_files(*paths)
