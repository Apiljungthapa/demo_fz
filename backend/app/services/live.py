"""Live updates for the screens of logged-in people, over one WebSocket per open tab.

After every change that succeeds (a POST, PUT, PATCH or DELETE under /api), the `LiveNews` middleware in app/main.py
works out from the address which parts of the screens it touches ("bookings", "rooms", "pos", "stock"...) and writes
one row to `live_events`. Each server process watches that small table and tells its open screens; the screens then
fetch fresh data through the normal, permission-checked API. So nothing private travels over the socket, and every
screen stays current without reloading the page.

The table lives in the database, so this works whichever server process the change was made in (production runs
several worker processes, each with its own sockets). A change made in this process wakes the watcher at once;
others are seen within `poll_seconds`. Nothing is read from the database while no screen is connected.

A new website booking is announced on its own (`booking.new`) to the people who look after rooms, who then see the
pop-up straight away.
"""
import asyncio
import logging
import time
from collections.abc import Iterable
from dataclasses import dataclass, field

from fastapi import WebSocket
from sqlalchemy import delete, func, select

from app.core.database import SessionLocal
from app.models import LiveEvent

log = logging.getLogger(__name__)

# Who is told about a new website booking (the same people the pop-up was for before: app/api/routes/admin/alerts.py).
ROOM_ALERT_PERMISSIONS = frozenset({"rooms", "frontdesk", "bookings"})
NEW_BOOKING = "booking.new"
EVERYTHING = "*"
KEEP_EVENTS = 5000  # rows older than this are removed now and then; a screen that missed that many reloads everything

# Which parts of the screens a change made through an address touches. The first prefix that matches wins.
# The topics the screens listen to are named in frontend/src/lib/live.ts.
PATH_TOPICS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("/api/admin/auth", ()),            # logging in or out, or a new password: nobody's screen changes
    ("/api/admin/pos/print", ()),       # printing a bill changes nothing
    ("/api/admin/audit", ("bookings",)),  # removed log entries: the history of a booking
    ("/api/admin/bookings", ("bookings", "rooms")),
    ("/api/admin/rooms", ("roomtypes", "rooms", "bookings")),
    ("/api/admin/prices", ("prices", "roomtypes")),
    ("/api/admin/rates", ("prices", "roomtypes", "bookings")),
    ("/api/admin/gallery", ("gallery",)),
    ("/api/admin/menu", ("menu", "pos")),
    ("/api/admin/staff", ("staff",)),
    ("/api/admin/biometric", ("biometric", "payroll")),
    ("/api/admin/pos/payroll", ("payroll",)),
    ("/api/admin/pos/orders", ("pos",)),
    ("/api/admin/pos/kitchen", ("pos",)),
    ("/api/admin/pos/bill-cancels", ("pos", "rooms", "stock", "bookings")),
    ("/api/admin/pos/tables", ("pos", "settings")),
    ("/api/admin/pos/outlets", ("pos", "settings")),
    ("/api/admin/pos/menu", ("menu", "pos", "stock")),
    ("/api/admin/pos/inventory", ("stock",)),
    ("/api/admin/pos/suppliers", ("stock",)),
    ("/api/admin/pos/purchases", ("stock",)),
    ("/api/admin/pos/stock-categories", ("stock",)),
    ("/api/admin/pos/units", ("stock",)),
    ("/api/admin/pos/settings", ("settings", "pos", "rooms")),
    ("/api/admin/pos/room-charges", ("rooms", "settings")),
    ("/api/admin/pos/rooms", ("rooms", "bookings", "settings")),
    ("/api/admin/pos/stays", ("rooms", "bookings")),
    ("/api/admin/pos/bookings", ("bookings", "rooms")),
    ("/api/admin/pos/reservations", ("bookings", "rooms")),
    ("/api/bookings", ("bookings", "rooms")),  # the website: a guest booking (see topics_for)
)


def topics_for(method: str, path: str) -> tuple[str, ...]:
    """The parts of the screens that a successful `method` request to `path` changes ("" when none)."""
    if method in ("GET", "HEAD", "OPTIONS") or not path.startswith("/api/"):
        return ()
    for prefix, topics in PATH_TOPICS:
        if path == prefix or path.startswith(prefix + "/"):
            if prefix == "/api/bookings" and path == prefix and method == "POST":
                return topics + (NEW_BOOKING,)
            if prefix == "/api/admin/pos/orders" and path.endswith(("/pay", "/charge-room", "/void")):
                return topics + ("stock", "rooms")  # a settled bill uses up stock; a room bill shows on the stay
            return topics
    # A change somewhere not listed above: tell every screen to look again rather than show something stale.
    return (EVERYTHING,) if path.startswith("/api/admin/") else ()


async def publish(topics: Iterable[str]) -> None:
    """Tell the open screens of every server process that these parts changed. Never fails the caller."""
    text = ",".join(sorted(set(topics)))[:255]
    if not text:
        return
    try:
        async with SessionLocal() as db:
            event = LiveEvent(topics=text)
            db.add(event)
            await db.commit()
            if event.id % 500 == 0:  # now and then, forget old news
                await db.execute(delete(LiveEvent).where(LiveEvent.id <= event.id - KEEP_EVENTS))
                await db.commit()
    except Exception:  # live news is a convenience: the change itself has already been saved
        _warn("Live updates: could not record a change")
    hub.poke()


_last_warning = 0.0


def _warn(text: str) -> None:
    global _last_warning
    if time.monotonic() - _last_warning > 60:  # at most once a minute, not once a request
        _last_warning = time.monotonic()
        log.exception(text)


@dataclass(eq=False)
class Client:
    ws: WebSocket
    admin_id: int
    permissions: frozenset[str]
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    @property
    def gets_booking_alerts(self) -> bool:
        return bool(self.permissions & ROOM_ALERT_PERMISSIONS)

    async def send(self, message: dict) -> None:
        async with self.lock:  # the watcher and the socket's own replies never write at the same moment
            await self.ws.send_json(message)


class LiveHub:
    def __init__(self, poll_seconds: float = 1.0):
        self.poll_seconds = poll_seconds
        self.clients: set[Client] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: asyncio.Event | None = None
        self._task: asyncio.Task | None = None
        self._last_id: int | None = None

    async def join(self, client: Client) -> None:
        loop = asyncio.get_running_loop()
        if self._loop is not loop:  # first socket in this process (tests start a fresh event loop each time)
            self._loop, self._wake, self._task, self._last_id = loop, asyncio.Event(), None, None
        self.clients.add(client)
        if self._last_id is None:
            self._last_id = await self._newest_id()
        if self._task is None or self._task.done():
            self._task = loop.create_task(self._watch())

    def leave(self, client: Client) -> None:
        self.clients.discard(client)

    def poke(self) -> None:
        """Something was just changed: look now. Safe to call from any thread, and when no screen is connected."""
        loop, wake = self._loop, self._wake
        if loop is None or wake is None or loop.is_closed() or not self.clients:
            return
        try:
            if asyncio.get_running_loop() is loop:
                wake.set()
                return
        except RuntimeError:
            pass
        loop.call_soon_threadsafe(wake.set)

    async def _newest_id(self) -> int:
        async with SessionLocal() as db:
            return int(await db.scalar(select(func.coalesce(func.max(LiveEvent.id), 0))) or 0)

    async def _watch(self) -> None:
        wake = self._wake
        while self.clients and wake is self._wake:
            try:
                await asyncio.wait_for(wake.wait(), self.poll_seconds)
            except TimeoutError:
                pass
            wake.clear()
            if not self.clients:
                break
            try:
                await self.check()
            except Exception:  # a database hiccup must not end live updates; try again on the next round
                _warn("Live updates: could not read the list of changes")
                await asyncio.sleep(self.poll_seconds)

    async def check(self) -> None:
        """Read the changes made since the last look and tell the screens."""
        limit = 1000
        async with SessionLocal() as db:
            rows = (await db.execute(
                select(LiveEvent.id, LiveEvent.topics).where(LiveEvent.id > (self._last_id or 0))
                .order_by(LiveEvent.id).limit(limit)
            )).all()
            if len(rows) == limit:  # far behind: skip to the newest and have every screen reload
                self._last_id = await self._newest_id()
                topics = {EVERYTHING}
            elif rows:
                self._last_id = rows[-1].id
                topics = {t for r in rows for t in r.topics.split(",") if t}
            else:
                return
        new_booking = NEW_BOOKING in topics
        topics.discard(NEW_BOOKING)
        changed = {"type": "changed", "topics": sorted(topics)} if topics else None
        alert = {"type": NEW_BOOKING} if new_booking else None
        await asyncio.gather(*(self._deliver(c, changed, alert) for c in list(self.clients)))

    async def _deliver(self, client: Client, changed: dict | None, alert: dict | None) -> None:
        try:
            if alert and client.gets_booking_alerts:
                await client.send(alert)
            if changed:
                await client.send(changed)
        except Exception:  # the tab was closed or the network dropped: forget the socket
            self.leave(client)


hub = LiveHub()
