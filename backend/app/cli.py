"""Command-line tasks.

    python -m app.cli create-admin --email you@example.com --name "Your Name"
    python -m app.cli create-admin --email desk@example.com --name "Front desk" --role staff
    python -m app.cli seed          # sample rooms, room photos, gallery photos and menu
"""

import argparse
import asyncio
import getpass
import json
import sys
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select

from app.core.database import SessionLocal, engine
from app.core.security import hash_password
from app.core.permissions import LEGACY_STAFF_PERMISSIONS
from app.models import AdminUser, GalleryPhoto, MenuCategory, MenuItem, Room, RoomImage
from app.schemas.admin import check_password_strength
from app.services.images import delete_files, save_image_bytes
from app.services.text import unique_room_slug

# Freely licensed stand-in photos (see seed/photos/credits.json). Replace them with
# photos of the real rooms before the site goes live.
SEED_PHOTOS = Path(__file__).parent / "seed" / "photos"

BASIC = ["Free Wi-Fi", "Private bathroom", "Hot water"]
COMFORT = BASIC + ["Wardrobe", "Television"]
PREMIUM = COMFORT + ["Air conditioning", "Tea and coffee kit"]
SUITE = PREMIUM + ["Sitting area", "Mini fridge", "Bathtub"]


def _room(name, kind, photos, price, capacity, beds, quantity, summary, description, amenities):
    return {"name": name, "kind": kind, "photos": photos, "price_per_night": Decimal(price), "capacity": capacity, "beds": beds,
            "quantity": quantity, "summary": summary, "description": description, "amenities": amenities}


SAMPLE_ROOMS = [
    _room("Economy Single", "single", ["room-single-economy.jpg"], 1500, 1, "1 single bed", 4,
          "A small, simple room for one. Sleeps 1.", "A compact room with a comfortable bed and a private bathroom. Good value for a short stay.", BASIC),
    _room("Standard Single", "single", ["single-1.jpg"], 1800, 1, "1 single bed", 4,
          "One bed by the window. For travelling alone. Sleeps 1.", "A quiet room with a single bed by the window, a bedside lamp and a small desk.", BASIC + ["Desk"]),
    _room("Comfort Single", "single", ["room-single-comfort.jpg"], 2100, 1, "1 large single bed", 3,
          "A wider bed and a reading lamp. Sleeps 1.", "A bigger single room with a wide bed, a reading lamp and a wardrobe.", COMFORT),
    _room("Standard Double", "double", ["double-1.jpg", "double-2.jpg"], 2500, 2, "1 double bed", 5,
          "One large bed with a lamp on each side. For couples. Sleeps 2.", "A large double bed with a lamp on each side and room to unpack.", COMFORT),
    _room("Classic Double", "double", ["room-double-queen.jpg", "room-double-classic.jpg"], 3000, 2, "1 queen bed", 4,
          "A queen bed and a warm, quiet room. Sleeps 2.", "A queen bed with a wooden headboard, a sitting chair and plenty of storage.", COMFORT),
    _room("Superior Double", "double", ["double-3.jpg", "room-double-balcony.jpg"], 3300, 2, "1 queen bed", 3,
          "A bright room with a balcony door. Sleeps 2.", "A queen bed, a desk and a door that opens to a small balcony.", PREMIUM + ["Balcony"]),
    _room("Deluxe Double", "double", ["room-double-deluxe.jpg"], 3600, 2, "1 king bed", 3,
          "A king bed and extra space. Sleeps 2.", "A king bed with soft bedding, air conditioning and a larger bathroom.", PREMIUM),
    _room("Economy Twin", "twin", ["room-twin-economy.jpg"], 2400, 2, "2 single beds", 3,
          "Two simple beds. For friends or colleagues. Sleeps 2.", "Two single beds with a bedside table between them.", BASIC + ["Wardrobe"]),
    _room("Standard Twin", "twin", ["twin-1.jpg", "twin-2.jpg"], 2800, 2, "2 single beds", 3,
          "Two separate beds with a window. Sleeps 2.", "Two single beds under a window, with a wardrobe and a desk.", COMFORT),
    _room("Comfort Twin", "twin", ["room-twin-comfort.jpg"], 3000, 2, "2 single beds", 2,
          "Two beds and an armchair. Sleeps 2.", "Two single beds, an armchair and a work desk.", COMFORT),
    _room("Deluxe Twin", "twin", ["room-twin-deluxe.jpg", "room-twin-garden.jpg"], 3500, 2, "2 single beds", 2,
          "A large twin room with a garden view. Sleeps 2.", "Two large beds, a desk and a big window that looks onto the garden.", PREMIUM + ["Garden view"]),
    _room("Family Room", "family", ["family-1.jpg", "family-2.jpg"], 4200, 3, "1 double bed and 1 single bed", 2,
          "A large bed and a single bed. For parents with a child. Sleeps 3.", "A double bed and a single bed in one large room with two windows.", COMFORT + ["Extra space"]),
    _room("Family Suite", "family", ["room-family-suite.jpg"], 5200, 4, "1 double bed and 2 single beds", 2,
          "A big bright room for a family of four. Sleeps 4.", "Three beds and a sitting area in one large room. Good for families or small groups.", PREMIUM + ["Sitting area"]),
    _room("Deluxe Suite", "suite", ["room-suite-canopy.jpg"], 7500, 2, "1 king four-poster bed", 2,
          "A four-poster bed and a separate sitting area. Sleeps 2.", "Our most romantic room, with a four-poster bed, soft curtains and a sitting area.", SUITE),
    _room("Executive Suite", "suite", ["room-suite-garden.jpg"], 9000, 3, "1 king bed and 1 sofa bed", 1,
          "The largest suite, opening onto the garden. Sleeps 3.", "A king bed, a sofa bed, a sitting area and doors that open onto the garden.", SUITE + ["Garden access"]),
]

# (section, note, [(dish, description, price, photo or None)])
SAMPLE_MENU = [
    ("Breakfast", "Served every morning, 7 to 10.", [
        ("Sel roti with aloo tarkari", "Ring-shaped rice bread with spiced potatoes", 180, None),
        ("Masala omelette", "Eggs, onion, tomato and green chilli, with toast", 160, None),
        ("Pancakes with honey", "Three soft pancakes", 220, None),
        ("Porridge", "With honey and nuts", 160, None),
    ]),
    ("Starters", "", [
        ("Vegetable samosa", "Two crisp samosas with chutney", 150, "dish-samosa.jpg"),
        ("Lentil soup", "Warm, with bread", 180, "dish-lentil-soup.jpg"),
        ("Vegetable pakoda", "Fried vegetable fritters", 160, None),
        ("French fries", "", 200, None),
    ]),
    ("Main dishes", "Lunch and dinner.", [
        ("Dal bhat set", "Rice, lentils, vegetables, pickle and papad", 350, "dish-dal-bhat.jpg"),
        ("Chicken momo", "Ten steamed dumplings with spicy sauce", 250, "dish-momo.jpg"),
        ("Chicken thukpa", "Noodle soup with vegetables", 280, "dish-thukpa.jpg"),
        ("Vegetable chowmein", "Stir-fried noodles", 220, None),
        ("Paneer butter masala", "With rice or naan", 420, None),
        ("Grilled fish", "Fish of the day with salad", 750, "dish-grilled-fish.jpg"),
        ("Club sandwich", "Chicken, egg and salad, with fries", 380, "dish-club-sandwich.jpg"),
    ]),
    ("Desserts", "", [
        ("Gulab jamun", "Two warm milk dumplings in syrup", 140, "dish-gulab-jamun.jpg"),
        ("Carrot cake", "Our house dessert", 240, None),
        ("Ice cream", "Vanilla, chocolate or strawberry", 160, None),
    ]),
    ("Drinks", "", [
        ("Masala tea", "", 60, "dish-masala-tea.jpg"),
        ("Coffee", "", 90, None),
        ("Fresh lime soda", "Sweet or salted", 120, None),
        ("Mango lassi", "", 150, None),
        ("Fresh juice", "Orange or watermelon", 170, None),
    ]),
]

SAMPLE_GALLERY = [
    ("hotel-reception.jpg", "hotel", "Reception"),
    ("hotel-veranda.jpg", "hotel", "The veranda"),
    ("restaurant-1.jpg", "restaurant", "The restaurant"),
    ("restaurant-2.jpg", "restaurant", "Dinner table"),
    ("restaurant-3.jpg", "restaurant", "Table for two"),
    ("restaurant-4.jpg", "restaurant", "Evening in the dining room"),
    ("restaurant-5.jpg", "restaurant", "By the windows"),
    ("restaurant-6.jpg", "restaurant", "Breakfast buffet"),
    ("room-suite-canopy.jpg", "rooms", "Deluxe suite"),
    ("room-double-deluxe.jpg", "rooms", "Deluxe double"),
    ("room-twin-garden.jpg", "rooms", "Twin room with a garden view"),
]


def ask_password() -> str | None:
    password = getpass.getpass("Password (10+ characters): ")
    if password != getpass.getpass("Repeat password: "):
        print("The passwords do not match.", file=sys.stderr)
        return None
    return password


async def create_admin(email: str, name: str, password: str, role: str = "admin") -> int:
    try:
        check_password_strength(password)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    async with SessionLocal() as db:
        query = select(AdminUser).where(func.lower(AdminUser.email) == email.lower())
        existing = (await db.scalars(query)).one_or_none()
        if existing:
            existing.password_hash = hash_password(password)
            existing.full_name = name or existing.full_name
            existing.is_active = True
            if existing.role != role:
                existing.role = role
                existing.user_type, existing.permissions = ("owner", None) if role == "admin" else ("reception", list(LEGACY_STAFF_PERMISSIONS))
            await db.commit()
            print(f"Updated the password for {existing.email}.")
            return 0
        db.add(AdminUser(
            email=email.lower(), full_name=name, role=role, password_hash=hash_password(password),
            user_type="owner" if role == "admin" else "reception",
            permissions=None if role == "admin" else list(LEGACY_STAFF_PERMISSIONS),
        ))
        await db.commit()
    print(f"Created admin {email.lower()}.")
    return 0


def _alt_texts() -> dict[str, str]:
    credits = json.loads((SEED_PHOTOS / "credits.json").read_text(encoding="utf-8"))
    return {c["file"]: c["alt"] for c in credits}


async def seed() -> int:
    """Add sample rooms, their photos and gallery photos. Skips anything already there."""
    alts = _alt_texts()
    saved_paths: list[str] = []
    try:
        async with SessionLocal() as db:
            rooms_added = photos_added = gallery_added = menu_added = 0

            # Everything is added only if it is not there yet, so your own rooms, dishes and photos are never touched.
            existing = set((await db.scalars(select(Room.name))).all())
            next_order = (await db.scalar(select(func.max(Room.sort_order)))) or 0
            for data in SAMPLE_ROOMS:
                if data["name"] in existing:
                    continue
                next_order += 1
                fields = {k: v for k, v in data.items() if k != "photos"}
                slug = await unique_room_slug(db, data["name"])
                db.add(Room(**fields, slug=slug, sort_order=next_order, images=[]))
                await db.flush()
                rooms_added += 1

            # Photos go to the sample rooms (matched by name) that have none yet.
            for data in SAMPLE_ROOMS:
                room = (await db.scalars(select(Room).where(Room.name == data["name"]))).one_or_none()
                if room is None or room.images:
                    continue
                for order, filename in enumerate(data["photos"]):
                    img = save_image_bytes((SEED_PHOTOS / filename).read_bytes(), filename, f"rooms/{room.id}")
                    saved_paths += [img.file_path, img.thumb_path]
                    room.images.append(RoomImage(
                        file_path=img.file_path, thumb_path=img.thumb_path, alt_text=alts.get(filename, room.name),
                        width=img.width, height=img.height, sort_order=order,
                    ))
                    photos_added += 1

            for c_order, (title, note, dishes) in enumerate(SAMPLE_MENU):
                category = (await db.scalars(select(MenuCategory).where(MenuCategory.title == title))).first()
                if category is None:
                    last = await db.scalar(select(func.max(MenuCategory.sort_order)))
                    category = MenuCategory(title=title, note=note, sort_order=(last if last is not None else -1) + 1, items=[])
                    db.add(category)
                    await db.flush()
                have = {i.name for i in category.items}
                for name, desc, price, photo in dishes:
                    if name in have:
                        continue
                    item = MenuItem(name=name, description=desc, price=Decimal(price), sort_order=len(category.items))
                    if photo:
                        img = save_image_bytes((SEED_PHOTOS / photo).read_bytes(), photo, "menu")
                        saved_paths += [img.file_path, img.thumb_path]
                        item.image_path, item.thumb_path = img.file_path, img.thumb_path
                    category.items.append(item)
                    menu_added += 1

            have_photos = set((await db.scalars(select(GalleryPhoto.caption).where(GalleryPhoto.caption != ""))).all())
            gallery_order = (await db.scalar(select(func.max(GalleryPhoto.sort_order)))) or 0
            for filename, category_name, caption in SAMPLE_GALLERY:
                if caption in have_photos:
                    continue
                gallery_order += 1
                img = save_image_bytes((SEED_PHOTOS / filename).read_bytes(), filename, "gallery")
                saved_paths += [img.file_path, img.thumb_path]
                db.add(GalleryPhoto(
                    file_path=img.file_path, thumb_path=img.thumb_path, caption=caption, category=category_name,
                    width=img.width, height=img.height, sort_order=gallery_order,
                ))
                gallery_added += 1
            await db.commit()
    except Exception:
        delete_files(*saved_paths)
        raise
    print(f"Added {rooms_added} rooms, {photos_added} room photos, {gallery_added} gallery photos and {menu_added} menu dishes.")
    if photos_added or gallery_added:
        print("These are freely licensed stand-in photos. Replace them with photos of your own rooms before going live.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    admin = sub.add_parser("create-admin", help="Create an admin login, or reset its password")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", default="")
    admin.add_argument("--role", choices=["admin", "staff"], default="admin", help="staff run the front desk, restaurant and stock")
    admin.add_argument("--password", help="Leave out to type it without it being shown")

    help_seed = "Add the four sample rooms, their photos and gallery photos (skips anything already there)"
    sub.add_parser("seed", help=help_seed)
    sub.add_parser("seed-rooms", help=help_seed)

    args = parser.parse_args(argv)
    if args.command == "create-admin":
        password = args.password if args.password is not None else ask_password()
        if password is None:
            return 1
        return asyncio.run(_run(create_admin(args.email, args.name, password, args.role)))
    return asyncio.run(_run(seed()))


async def _run(task) -> int:
    try:
        return await task
    finally:
        await engine.dispose()  # close the connections before the event loop ends


if __name__ == "__main__":
    raise SystemExit(main())
