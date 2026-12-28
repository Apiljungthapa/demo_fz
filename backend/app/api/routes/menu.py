from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import DB
from app.models import MenuCategory
from app.schemas.menu import MenuCategoryOut

router = APIRouter(prefix="/menu", tags=["menu"])


@router.get("", response_model=list[MenuCategoryOut])
async def public_menu(db: DB):
    """The restaurant menu: every section that has at least one dish on offer."""
    categories = (await db.scalars(select(MenuCategory).order_by(MenuCategory.sort_order, MenuCategory.id))).all()
    result = []
    for category in categories:
        available = [i for i in category.items if i.is_available]
        if available:
            out = MenuCategoryOut.model_validate(category)
            out.items = [i for i in out.items if i.is_available]
            result.append(out)
    return result
