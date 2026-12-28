from typing import Annotated

from pydantic import BaseModel, Field, computed_field

from app.schemas.common import Money, MoneyIn, ORMModel, Str, media_url


class MenuItemOut(ORMModel):
    id: int
    category_id: int
    name: str
    description: str
    price: Money
    image_path: str = Field(exclude=True)
    thumb_path: str = Field(exclude=True)
    is_available: bool
    sort_order: int
    name_ne: str = ""

    @computed_field
    @property
    def image_url(self) -> str | None:
        return media_url(self.image_path) if self.image_path else None

    @computed_field
    @property
    def thumb_url(self) -> str | None:
        return media_url(self.thumb_path) if self.thumb_path else None


class MenuCategoryOut(ORMModel):
    id: int
    title: str
    note: str
    sort_order: int
    items: list[MenuItemOut]


class MenuCategoryIn(BaseModel):
    title: Annotated[Str, Field(min_length=1, max_length=80)]
    note: Annotated[Str, Field(max_length=200)] = ""


class MenuItemIn(BaseModel):
    category_id: int
    name: Annotated[Str, Field(min_length=1, max_length=100)]
    description: Annotated[Str, Field(max_length=200)] = ""
    price: MoneyIn
    is_available: bool = True
    name_ne: Annotated[Str, Field(max_length=100)] = ""


class MenuItemUpdate(BaseModel):
    category_id: int | None = None
    name: Annotated[Str, Field(min_length=1, max_length=100)] | None = None
    description: Annotated[Str, Field(max_length=200)] | None = None
    price: MoneyIn | None = None
    is_available: bool | None = None
    name_ne: Annotated[Str, Field(max_length=100)] | None = None


class MenuOrder(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
