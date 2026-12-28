from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from sqlalchemy import func, select

from app.api.deps import DB, permitted
from app.models import MenuCategory, MenuItem
from app.schemas.menu import MenuCategoryIn, MenuCategoryOut, MenuItemIn, MenuItemOut, MenuItemUpdate, MenuOrder
from app.services.images import delete_files, save_upload

MenuAdmin = permitted("menu")

router = APIRouter(prefix="/menu", tags=["admin: menu"])

MAX_CATEGORIES = 30
MAX_ITEMS_PER_CATEGORY = 100


async def _category(db: DB, category_id: int) -> MenuCategory:
    category = await db.get(MenuCategory, category_id)
    if category is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Menu section not found.")
    return category


async def _item(db: DB, item_id: int) -> MenuItem:
    item = await db.get(MenuItem, item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Dish not found.")
    return item


async def _all(db: DB) -> list[MenuCategory]:
    return list((await db.scalars(select(MenuCategory).order_by(MenuCategory.sort_order, MenuCategory.id))).all())


@router.get("", response_model=list[MenuCategoryOut])
async def list_menu(admin: MenuAdmin, db: DB):
    return await _all(db)


# ----- Sections -------------------------------------------------------------


@router.post("/categories", response_model=MenuCategoryOut, status_code=status.HTTP_201_CREATED)
async def create_category(data: MenuCategoryIn, admin: MenuAdmin, db: DB):
    count = await db.scalar(select(func.count()).select_from(MenuCategory)) or 0
    if count >= MAX_CATEGORIES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"The menu can have at most {MAX_CATEGORIES} sections.")
    last = await db.scalar(select(func.max(MenuCategory.sort_order)))
    category = MenuCategory(title=data.title, note=data.note, sort_order=(last if last is not None else -1) + 1, items=[])
    db.add(category)
    await db.commit()
    return category


@router.put("/categories/order", response_model=list[MenuCategoryOut])
async def reorder_categories(data: MenuOrder, admin: MenuAdmin, db: DB):
    categories = {c.id: c for c in await _all(db)}
    if set(data.ids) != set(categories) or len(data.ids) != len(categories):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Send every section exactly once.")
    for position, category_id in enumerate(data.ids):
        categories[category_id].sort_order = position
    await db.commit()
    return await _all(db)


@router.patch("/categories/{category_id}", response_model=MenuCategoryOut)
async def update_category(category_id: int, data: MenuCategoryIn, admin: MenuAdmin, db: DB):
    category = await _category(db, category_id)
    category.title = data.title
    category.note = data.note
    await db.commit()
    return category


@router.delete("/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(category_id: int, admin: MenuAdmin, db: DB):
    category = await _category(db, category_id)
    paths = [p for item in category.items for p in (item.image_path, item.thumb_path)]
    await db.delete(category)
    await db.commit()
    delete_files(*paths)


@router.put("/categories/{category_id}/items/order", response_model=MenuCategoryOut)
async def reorder_items(category_id: int, data: MenuOrder, admin: MenuAdmin, db: DB):
    category = await _category(db, category_id)
    items = {i.id: i for i in category.items}
    if set(data.ids) != set(items) or len(data.ids) != len(items):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Send every dish of this section exactly once.")
    for position, item_id in enumerate(data.ids):
        items[item_id].sort_order = position
    await db.commit()
    await db.refresh(category, attribute_names=["items"])
    return category


# ----- Dishes ---------------------------------------------------------------


@router.post("/items", response_model=MenuItemOut, status_code=status.HTTP_201_CREATED)
async def create_item(data: MenuItemIn, admin: MenuAdmin, db: DB):
    await _category(db, data.category_id)
    count = await db.scalar(select(func.count()).select_from(MenuItem).where(MenuItem.category_id == data.category_id)) or 0
    if count >= MAX_ITEMS_PER_CATEGORY:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"A section can have at most {MAX_ITEMS_PER_CATEGORY} dishes.")
    last = await db.scalar(select(func.max(MenuItem.sort_order)).where(MenuItem.category_id == data.category_id))
    item = MenuItem(**data.model_dump(), sort_order=(last if last is not None else -1) + 1)
    db.add(item)
    await db.commit()
    return item


@router.patch("/items/{item_id}", response_model=MenuItemOut)
async def update_item(item_id: int, data: MenuItemUpdate, admin: MenuAdmin, db: DB):
    item = await _item(db, item_id)
    changes = data.model_dump(exclude_unset=True)
    for field in ("name", "price", "category_id", "is_available", "name_ne"):
        if field in changes and changes[field] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"{field.replace('_', ' ')} cannot be empty.")
    if "category_id" in changes and changes["category_id"] != item.category_id:
        await _category(db, changes["category_id"])
        last = await db.scalar(select(func.max(MenuItem.sort_order)).where(MenuItem.category_id == changes["category_id"]))
        item.sort_order = (last if last is not None else -1) + 1
    for field, value in changes.items():
        setattr(item, field, value)
    await db.commit()
    return item


@router.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_item(item_id: int, admin: MenuAdmin, db: DB):
    item = await _item(db, item_id)
    paths = (item.image_path, item.thumb_path)
    await db.delete(item)
    await db.commit()
    delete_files(*paths)


@router.post("/items/{item_id}/image", response_model=MenuItemOut)
async def set_item_image(item_id: int, admin: MenuAdmin, db: DB, file: Annotated[UploadFile, File()]):
    """Add or replace the photo of a dish."""
    item = await _item(db, item_id)
    saved = await save_upload(file, "menu")
    old = (item.image_path, item.thumb_path)
    item.image_path, item.thumb_path = saved.file_path, saved.thumb_path
    await db.commit()
    delete_files(*old)
    return item


@router.delete("/items/{item_id}/image", response_model=MenuItemOut)
async def remove_item_image(item_id: int, admin: MenuAdmin, db: DB):
    item = await _item(db, item_id)
    old = (item.image_path, item.thumb_path)
    item.image_path = item.thumb_path = ""
    await db.commit()
    delete_files(*old)
    return item
