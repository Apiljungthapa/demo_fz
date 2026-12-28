from sqlalchemy import func, select

from app import cli
from app.core.config import settings
from app.models import GalleryPhoto, MenuItem, Room, RoomImage
from tests.conftest import make_room


def test_seed_adds_rooms_photos_and_gallery_once(client, db):
    assert cli.main(["seed"]) == 0

    assert db.scalar(select(func.count()).select_from(Room)) == 15
    assert db.scalar(select(func.count()).select_from(RoomImage)) == 21
    assert db.scalar(select(func.count()).select_from(GalleryPhoto)) == 11
    assert db.scalar(select(func.count()).select_from(MenuItem)) == 23
    assert len(client.get("/api/menu").json()) == 5

    rooms = client.get("/api/rooms").json()
    double = next(r for r in rooms if r["name"] == "Standard Double")
    assert len(double["images"]) == 2
    assert double["images"][0]["alt_text"] == "Large double bed with a lamp on each side"
    first = db.scalars(select(RoomImage).order_by(RoomImage.id)).first()
    assert (settings.media_root / first.file_path).is_file()
    assert (settings.media_root / first.thumb_path).is_file()

    # Running it again adds nothing.
    assert cli.main(["seed"]) == 0
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(RoomImage)) == 21
    assert db.scalar(select(func.count()).select_from(GalleryPhoto)) == 11


def test_seed_adds_photos_to_existing_sample_rooms_without_photos(client, db):
    make_room(db, name="Standard Twin", slug="standard-twin", kind="twin")
    assert cli.main(["seed"]) == 0
    db.expire_all()
    # Your own room is kept (not duplicated), and it gets the sample photos.
    assert db.scalar(select(func.count()).select_from(Room)) == 15
    twin = db.scalars(select(Room).where(Room.name == "Standard Twin")).one()
    assert len(twin.images) == 2
