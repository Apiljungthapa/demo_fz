from decimal import Decimal
from typing import Annotated, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, StringConstraints

from app.core.config import settings

T = TypeVar("T")

# Money is stored as an exact decimal and sent to the browser as a plain number.
Money = Annotated[Decimal, PlainSerializer(lambda v: float(v), return_type=float, when_used="json")]
MoneyIn = Annotated[Decimal, Field(ge=0, le=10_000_000, max_digits=10, decimal_places=2)]

Str = Annotated[str, StringConstraints(strip_whitespace=True)]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int


def media_url(path: str) -> str:
    return f"{settings.media_url}/{path}"


class Message(BaseModel):
    detail: str
