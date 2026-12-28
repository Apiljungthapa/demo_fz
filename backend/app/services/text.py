import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Room


def slugify(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return value[:90] or "room"


async def unique_room_slug(db: AsyncSession, base: str, exclude_id: int | None = None) -> str:
    base = slugify(base)
    slug, n = base, 2
    while True:
        query = select(Room.id).where(Room.slug == slug)
        if exclude_id is not None:
            query = query.where(Room.id != exclude_id)
        if await db.scalar(query) is None:
            return slug
        slug, n = f"{base}-{n}", n + 1
