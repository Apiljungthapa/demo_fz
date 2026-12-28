"""Test setup. Settings are read when the app is imported, so the environment is set first.

The app runs on SQLite through its asyncio driver by default. Set TEST_DATABASE_URL to an
empty MySQL database (mysql+aiomysql://user:password@host:3306/forthpos_test) to run the
tests there instead. Test helpers that prepare data use a plain (synchronous) connection to
the same database.
"""

import os
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="forthpos-tests-"))
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite+aiosqlite:///{(_tmp / 'test.db').as_posix()}")
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-for-hs256"
os.environ["MEDIA_ROOT"] = str(_tmp / "media")
os.environ["CORS_ORIGINS"] = "http://localhost:5173"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import create_engine, event  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import Base  # noqa: E402
from app.core.ratelimit import booking_limiter, login_limiter, lookup_limiter, payment_limiter  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AdminUser, Booking, Room, RoomUnit  # noqa: E402

ADMIN_EMAIL = "owner@example.com"
ADMIN_PASSWORD = "correct-horse-42"

# The same database through a synchronous driver, for setting up and checking test data.
sync_url = settings.database_url.replace("+aiosqlite", "").replace("+aiomysql", "+pymysql")
# READ COMMITTED like the app, so checks see what API calls have just committed.
sync_engine = create_engine(sync_url, **({} if sync_url.startswith("sqlite") else {"isolation_level": "READ COMMITTED"}))
if sync_url.startswith("sqlite"):

    @event.listens_for(sync_engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")


SyncSession = sessionmaker(sync_engine, expire_on_commit=False)


def pytest_sessionfinish(session, exitstatus):
    sync_engine.dispose()
    shutil.rmtree(_tmp, ignore_errors=True)


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(sync_engine)
    Base.metadata.create_all(sync_engine)
    login_limiter.reset()
    booking_limiter.reset()
    payment_limiter.reset()
    lookup_limiter.reset()
    yield


@pytest.fixture
def db():
    with SyncSession() as session:
        yield session


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def bearer(client) -> dict:
    """The login lives in a cookie. Tests take it out and send it as a Bearer header instead (which needs no CSRF value),
    and empty the cookie jar, so "not logged in" requests stay not logged in."""
    token = client.cookies.get("forthpos_session_admin") or client.cookies.get("forthpos_session_staff")
    assert token, "no login cookie was set"
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin_headers(client, db):
    db.add(AdminUser(email=ADMIN_EMAIL, full_name="Owner", password_hash=hash_password(ADMIN_PASSWORD)))
    db.commit()
    res = client.post("/api/admin/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert res.status_code == 200, res.text
    return bearer(client)


STAFF_EMAIL = "desk@example.com"
STAFF_PASSWORD = "front-desk-2026"


@pytest.fixture
def staff_headers(client, db):
    db.add(AdminUser(email=STAFF_EMAIL, full_name="Front desk", role="staff", password_hash=hash_password(STAFF_PASSWORD)))
    db.commit()
    res = client.post("/api/admin/auth/login", json={"email": STAFF_EMAIL, "password": STAFF_PASSWORD, "portal": "staff"})
    assert res.status_code == 200, res.text
    return bearer(client)


def make_room(db, **overrides) -> Room:
    values = dict(
        name="Double room", slug="double-room", kind="double", summary="One large bed.",
        price_per_night=Decimal("2500"), capacity=2, beds="1 double bed", quantity=1, amenities=["Wi-Fi"],
    )
    values.update(overrides)
    room = Room(**values)
    db.add(room)
    db.commit()
    db.refresh(room)
    return room


@pytest.fixture
def room(db) -> Room:
    return make_room(db)


def keep_room(client, db, headers, booking_id: int, number: str | None = None) -> int:
    """A booking is confirmed only with a room number kept for the guest: add a numbered room of the booked type
    (unless `number` names one that exists) and keep it for the booking. Returns the room's id."""
    db.expire_all()
    booking = db.get(Booking, booking_id)
    unit = db.query(RoomUnit).filter_by(number=number).one_or_none() if number else None
    if unit is None:
        unit = RoomUnit(number=number or f"K{booking_id}", room_type_id=booking.room_id, floor=1, status="available")
        db.add(unit)
        db.commit()
    res = client.post(f"/api/admin/pos/bookings/{booking_id}/room", headers=headers, json={"unit_id": unit.id})
    assert res.status_code == 200, res.text
    return unit.id


def stay(start_in_days: int = 3, nights: int = 2) -> tuple[str, str]:
    check_in = settings.today() + timedelta(days=start_in_days)
    return check_in.isoformat(), (check_in + timedelta(days=nights)).isoformat()


def guest(**overrides) -> dict:
    data = dict(
        title="Ms", first_name="Asha", last_name="Rao", email="asha@example.com",
        phone="+91 98765 43210", guests=2, special_requests="",
    )
    data.update(overrides)
    return data


def png_bytes(size=(1200, 800), color=(200, 30, 30)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()
