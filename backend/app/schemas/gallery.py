from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, computed_field

from app.models import GalleryCategory
from app.schemas.common import ORMModel, Str, media_url


class GalleryPhotoOut(ORMModel):
    id: int
    file_path: str = Field(exclude=True)
    thumb_path: str = Field(exclude=True)
    caption: str
    category: str
    width: int
    height: int
    sort_order: int
    created_at: datetime

    @computed_field
    @property
    def url(self) -> str:
        return media_url(self.file_path)

    @computed_field
    @property
    def thumb_url(self) -> str:
        return media_url(self.thumb_path)


class GalleryPhotoUpdate(BaseModel):
    caption: Annotated[Str, Field(max_length=120)] | None = None
    category: GalleryCategory | None = None


class GalleryOrder(BaseModel):
    photo_ids: list[int] = Field(min_length=1, max_length=500)


class PublicPhoto(BaseModel):
    """One photo on the public site: a gallery photo or a room photo."""

    key: str
    url: str
    thumb_url: str
    caption: str
    category: str
    width: int
    height: int
    room_slug: str | None = None
