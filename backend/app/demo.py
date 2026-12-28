"""The ForthPOS demo: one command prepares a sample hotel and starts the whole system on one address.

    python -m app.demo                 start (a fresh sample hotel is made on the first start of each day)
    python -m app.demo --fresh         throw away all changes and start with a new sample hotel
    python -m app.demo --keep          start with yesterday's data as it is
    python -m app.demo --host 0.0.0.0  let other computers and phones on the same network open it

Everything is made up: the hotel, its people, its guests and its bills. The data lives in backend/demo-data
(one SQLite file and the photos). Nothing outside that folder is touched.
"""

import argparse
import os
import random
import secrets
import shutil
import subprocess
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BACKEND = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("DEMO_DATA_DIR", BACKEND / "demo-data")).resolve()
PASSWORD = os.environ.get("DEMO_PASSWORD") or "ForthPOS-2026"
DAYS = 30  # how much history the reports have

# (type, name, login). The part before the @ also links the login to an employee in payroll.
PEOPLE = [
    ("owner", "Demo Owner", "admin@forthpos.demo"),
    ("manager", "Ram Bahadur Thapa", "manager@forthpos.demo"),
    ("reception", "Sita Gurung", "reception@forthpos.demo"),
    ("waiter", "Maya Tamang", "waiter@forthpos.demo"),
    ("kitchen", "Hari Prasad Sharma", "kitchen@forthpos.demo"),
    ("store", "Kamala Rai", "store@forthpos.demo"),
]


def prepare_environment() -> None:
    """Settings for the demo. Must run before app.core.config is imported. Values already set outside win."""
    DATA.mkdir(parents=True, exist_ok=True)
    secret = DATA / "secret.txt"
    if not secret.exists():
        secret.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        secret.chmod(0o600)
    # Not taken from outside: the demo must never open (or fill) a real hotel's database.
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{(DATA / 'demo.db').as_posix()}"
    os.environ["MEDIA_ROOT"] = str(DATA / "media")
    os.environ.setdefault("SECRET_KEY", secret.read_text(encoding="utf-8").strip())
    os.environ.setdefault("FRONTEND_DIST", str(BACKEND.parent / "frontend" / "dist"))
    os.environ.setdefault("BIOMETRIC_POLL_SECONDS", "0")


# ---------------------------------------------------------------- the sample hotel
class Clock:
    """The date and time the app believes it is, while the sample month is played."""
    at: datetime

    def to(self, day: date, hour: int, minute: int = 0) -> None:
        self.at = datetime.combine(day, time(hour, minute))


def install_clock(clock: Clock) -> None:
    from sqlalchemy import event

    from app.core.config import Settings, settings
    from app.core.database import Base
    from app.models.mixins import UTCDateTime
    from app.pos import core

    Settings.now = lambda self: clock.at.replace(tzinfo=self.tz)
    real = {"now": core.now, "today": core.today}
    fake = {"now": lambda: clock.at, "today": lambda: clock.at.date()}
    for name, module in list(sys.modules.items()):
        if name.startswith("app.") and module is not None:
            for word, original in real.items():
                if getattr(module, word, None) is original:
                    setattr(module, word, fake[word])

    @event.listens_for(Base, "before_insert", propagate=True)
    def _stamp(mapper, _connection, row):
        moment = clock.at.replace(tzinfo=settings.tz).astimezone(UTC)
        for column in ("created_at", "updated_at"):
            if column in mapper.columns and isinstance(mapper.columns[column].type, UTCDateTime):
                setattr(row, column, moment)


GUESTS = [("Mr", "Aarav", "Sharma", "Nepali"), ("Ms", "Priya", "Verma", "Indian"), ("Mr", "James", "Wilson", "British"), ("Mrs", "Anita", "Karki", "Nepali"),
          ("Mr", "Suman", "Adhikari", "Nepali"), ("Ms", "Emma", "Fischer", "German"), ("Mr", "Rohit", "Mehta", "Indian"), ("Ms", "Nisha", "Poudel", "Nepali"),
          ("Mr", "Lucas", "Martin", "French"), ("Mrs", "Gita", "Shrestha", "Nepali"), ("Mr", "Deepak", "Joshi", "Nepali"), ("Ms", "Olivia", "Brown", "Australian"),
          ("Mr", "Kenji", "Tanaka", "Japanese"), ("Ms", "Sarita", "Lama", "Nepali"), ("Mr", "Bishal", "Rana", "Nepali"), ("Mr", "Arjun", "Nair", "Indian")]

# item -> (category, unit, cost, opening stock, reorder level)
STOCK = {
    "Chicken": ("Food", "kg", 520, 40, 8), "Flour": ("Food", "kg", 90, 60, 10), "Rice": ("Food", "kg", 110, 90, 15), "Lentils": ("Food", "kg", 180, 30, 5),
    "Potato": ("Food", "kg", 60, 50, 10), "Mixed vegetables": ("Food", "kg", 90, 50, 10), "Paneer": ("Food", "kg", 850, 15, 3), "Fish": ("Food", "kg", 700, 18, 4),
    "Eggs": ("Food", "pcs", 18, 400, 60), "Noodles": ("Food", "kg", 150, 30, 5), "Milk": ("Drinks", "ltr", 110, 60, 12), "Tea leaves": ("Drinks", "kg", 800, 6, 1),
    "Coffee powder": ("Drinks", "kg", 1800, 4, 1), "Cooking oil": ("Food", "ltr", 260, 30, 6), "Bath soap": ("Housekeeping", "pcs", 25, 200, 50),
    "Toilet paper": ("Housekeeping", "pcs", 40, 18, 40),
}
RECIPES = {
    "Chicken momo": {"Chicken": 0.15, "Flour": 0.1, "Cooking oil": 0.01}, "Dal bhat set": {"Rice": 0.2, "Lentils": 0.08, "Mixed vegetables": 0.15},
    "Chicken thukpa": {"Noodles": 0.12, "Chicken": 0.08, "Mixed vegetables": 0.05}, "Vegetable chowmein": {"Noodles": 0.15, "Mixed vegetables": 0.1, "Cooking oil": 0.02},
    "Paneer butter masala": {"Paneer": 0.15, "Rice": 0.15}, "Grilled fish": {"Fish": 0.25, "Cooking oil": 0.02}, "Club sandwich": {"Chicken": 0.08, "Eggs": 1, "Potato": 0.15},
    "Vegetable samosa": {"Potato": 0.12, "Flour": 0.06, "Cooking oil": 0.03}, "French fries": {"Potato": 0.25, "Cooking oil": 0.04}, "Masala omelette": {"Eggs": 2},
    "Masala tea": {"Milk": 0.1, "Tea leaves": 0.005}, "Coffee": {"Milk": 0.08, "Coffee powder": 0.01}, "Mango lassi": {"Milk": 0.15},
}
BREAKFAST = ["Sel roti with aloo tarkari", "Masala omelette", "Pancakes with honey", "Porridge", "Masala tea", "Coffee"]
MEALS = ["Dal bhat set", "Dal bhat set", "Chicken momo", "Chicken momo", "Chicken thukpa", "Vegetable chowmein", "Paneer butter masala", "Grilled fish", "Club sandwich",
         "Vegetable samosa", "French fries", "Lentil soup", "Gulab jamun", "Masala tea", "Coffee", "Mango lassi", "Fresh lime soda"]
# one entry per room: number -> room type
UNITS = {"101": "Standard Single", "102": "Standard Single", "103": "Economy Single", "104": "Comfort Single", "105": "Economy Twin",
         "201": "Standard Double", "202": "Standard Double", "203": "Standard Double", "204": "Classic Double", "205": "Classic Double", "206": "Superior Double",
         "301": "Deluxe Double", "302": "Deluxe Double", "303": "Standard Twin", "304": "Standard Twin", "305": "Comfort Twin", "306": "Deluxe Twin",
         "401": "Family Room", "402": "Family Room", "403": "Family Suite", "501": "Deluxe Suite", "502": "Executive Suite"}


def seed() -> None:
    """Play a month in the sample hotel through the app's own API, so every bill, stock level and report agrees."""
    import logging

    from fastapi.testclient import TestClient
    from sqlalchemy import event

    from app.core.database import SyncSession, engine, sync_engine
    from app.core.ratelimit import booking_limiter, login_limiter
    from app.core.security import hash_password
    from app.main import app
    from app.models import AdminUser, Booking
    from app.pos.services.payroll_seed import seed_demo

    logging.disable(logging.INFO)
    for e in (engine.sync_engine, sync_engine):
        event.listen(e, "connect", lambda c, _: c.execute("PRAGMA synchronous=OFF"))  # faster; only while filling the new file

    rnd = random.Random(2026)
    clock = Clock()
    from app.core.config import settings
    clock.at = finish = settings.now().replace(tzinfo=None, microsecond=0)
    today = finish.date()
    install_clock(clock)
    first = today - timedelta(days=DAYS)
    clock.to(first, 7)

    with SyncSession() as db:
        db.add(AdminUser(email=PEOPLE[0][2], full_name=PEOPLE[0][1], role="admin", user_type="owner", password_hash=hash_password(PASSWORD)))
        db.commit()

    OPS, ADMIN = "/api/admin/pos", "/api/admin"
    with TestClient(app) as client:
        tokens: dict[str, dict] = {}

        def call(who, method, path, **kw):
            res = client.request(method, path, headers=tokens.get(who), **kw)
            if res.status_code >= 400:
                raise RuntimeError(f"Sample data: {who} {method} {path} -> {res.status_code} {res.text[:300]}")
            return res.json() if res.content else None

        def login(kind, email):
            login_limiter.reset()
            portal = "admin" if kind == "owner" else "staff"
            call(None, "POST", f"{ADMIN}/auth/login", json={"email": email, "password": PASSWORD, "portal": portal})
            tokens[kind] = {"Authorization": f"Bearer {client.cookies.get(f'forthpos_session_{portal}')}"}
            client.cookies.clear()

        # ---- the owner sets the hotel up
        login("owner", PEOPLE[0][2])
        call("owner", "PUT", f"{OPS}/settings", json={"business_name": "ForthPOS Demo Hotel", "address": "Demo Street 1, Kathmandu, Nepal", "phone": "01-0000000",
                                                      "pan": "000000000", "tax_mode": "vat", "vat_rate": 13, "service_rate": 10})
        for kind, name, email in PEOPLE[1:]:
            call("owner", "POST", f"{ADMIN}/staff", json={"email": email, "full_name": name, "password": PASSWORD, "user_type": kind})
            login(kind, email)
        types = {t["name"]: t for t in call(None, "GET", "/api/rooms")}
        units = {n: call("owner", "POST", f"{OPS}/rooms", json={"number": n, "room_type_id": types[t]["id"], "floor": int(n[0])})["id"] for n, t in UNITS.items()}
        # Kinds without a numbered room are not sold in this hotel, and a kind is sold as often as it has rooms.
        tables = [call("owner", "POST", f"{OPS}/tables", json={"name": f"T{i}", "seats": s})["id"] for i, s in enumerate([2, 2, 4, 4, 4, 4, 6, 6, 8, 10], 1)]
        dishes = {i["name"]: i["id"] for c in call("waiter", "GET", f"{OPS}/menu") for i in c["items"]}

        # ---- the store keeper fills the store
        suppliers = [call("store", "POST", f"{OPS}/suppliers", json=s)["id"] for s in (
            {"name": "Sample Foods Supplier", "phone": "01-0000001", "address": "Kathmandu", "pan": "000000001"},
            {"name": "Sample Dairy", "phone": "01-0000002", "address": "Lalitpur", "pan": "000000002"},
            {"name": "Sample Housekeeping Store", "phone": "01-0000003", "address": "Bhaktapur"})]
        stock = {n: call("store", "POST", f"{OPS}/inventory", json={"name": n, "category": c, "unit": u, "cost": cost, "opening_stock": o, "reorder_level": r,
                                                                  "supplier_id": suppliers[{"Food": 0, "Drinks": 1}.get(c, 2)]})["id"]
                 for n, (c, u, cost, o, r) in STOCK.items()}
        for dish, uses in RECIPES.items():
            call("owner", "PUT", f"{OPS}/menu/items/{dishes[dish]}/recipe", json={"recipe": [{"inv_item_id": stock[i], "qty": q} for i, q in uses.items()]})

        taken: dict[str, set[date]] = {n: set() for n in UNITS}  # nights each room is given away
        arrivals: dict[date, list[tuple[int, str, tuple]]] = {}  # booking id, room, guest
        leaving: dict[date, list[tuple[int, str]]] = {}
        in_house: dict[int, str] = {}
        method = lambda: rnd.choices(["cash", "fonepay", "esewa", "khalti"], [5, 4, 2, 1])[0]  # noqa: E731
        phone = lambda: f"98000{rnd.randint(10000, 99999)}"  # noqa: E731

        def nights_of(start, n):
            return {start + timedelta(days=i) for i in range(n)}

        def free_room(start, n):
            choice = [u for u in UNITS if not taken[u] & nights_of(start, n)]
            return rnd.choice(choice) if choice else None

        def book(start, n, how="website", confirm=True):
            room = free_room(start, n)
            if not room:
                return
            kind, g = types[UNITS[room]], rnd.choice(GUESTS)
            title, one, two, _ = g
            email = f"{one}.{two}@example.com".lower()
            people = min(kind["capacity"], rnd.randint(1, 2))
            if how == "website":
                booking_limiter.reset()
                made = call(None, "POST", "/api/bookings", json={
                    "room_id": kind["id"], "check_in": start.isoformat(), "check_out": (start + timedelta(days=n)).isoformat(), "guests": people, "title": title,
                    "first_name": one, "last_name": two, "email": email, "phone": phone(), "special_requests": rnd.choice(["", "", "Quiet room, please", "Late arrival, around 8 pm"])})
                with SyncSession() as db:
                    bid = db.query(Booking.id).filter(Booking.reference == made["reference"]).scalar()
                if confirm:
                    call("reception", "POST", f"{OPS}/bookings/{bid}/room", json={"unit_id": units[room]})
                    call("reception", "PATCH", f"{ADMIN}/bookings/{bid}", json={"status": "confirmed"})
            else:
                call("reception", "POST", f"{OPS}/reservations", json={
                    "room_type_id": kind["id"], "unit_id": units[room], "check_in": start.isoformat(), "check_out": (start + timedelta(days=n)).isoformat(),
                    "guests": people, "title": title, "first_name": one, "last_name": two, "phone": phone(), "email": email, "source": how})
                with SyncSession() as db:
                    bid = db.query(Booking.id).order_by(Booking.id.desc()).limit(1).scalar()
            taken[room] |= nights_of(start, n)
            if confirm:
                arrivals.setdefault(start, []).append((bid, room, g, n))

        def check_in(room, g, n, bid=None):
            body = {"room_id": units[room], "nationality": g[3], "id_type": "Citizenship" if g[3] == "Nepali" else "Passport", "id_number": f"SAMPLE-{rnd.randint(1000, 9999)}"}
            if bid:
                stay = call("reception", "POST", f"{OPS}/bookings/{bid}/check-in", json=body)
            else:
                stay = call("reception", "POST", f"{OPS}/stays", json={**body, "guest_name": f"{g[1]} {g[2]}", "phone": phone(), "nights": n,
                                                                     "advance": {"method": method(), "amount": 1000}})
            in_house[stay["id"]] = room
            leaving.setdefault(clock.at.date() + timedelta(days=n), []).append((stay["id"], room))
            if rnd.random() < 0.4:
                call("reception", "POST", f"{OPS}/stays/{stay['id']}/folio", json=rnd.choice([
                    {"description": "Laundry", "qty": rnd.randint(1, 4), "price": 300}, {"description": "Airport pickup", "qty": 1, "price": 1200}]))

        def check_out(sid, room):
            due = call("reception", "GET", f"{OPS}/stays/{sid}")["bill"]["due"]
            call("reception", "POST", f"{OPS}/stays/{sid}/checkout", json={"payments": [{"method": method(), "amount": due}] if due > 0 else []})
            in_house.pop(sid)
            call("reception", "POST", f"{OPS}/rooms/{units[room]}/status", json={"status": "available"})

        def order(names, table=None, send=True):
            o = call("waiter", "POST", f"{OPS}/orders", json={"table_id": table} if table else {"kind": "takeaway", "customer": rnd.choice(GUESTS)[1]})
            for name in names:
                o = call("waiter", "POST", f"{OPS}/orders/{o['id']}/items", json={"menu_item_id": dishes[name], "qty": rnd.choice([1, 1, 2, 2, 3])})
            if send:
                call("waiter", "POST", f"{OPS}/orders/{o['id']}/kot")
            return o

        def tickets(oid, status):
            from app.models import Kot
            with SyncSession() as db:
                ids = [k for (k,) in db.query(Kot.id).filter(Kot.order_id == oid)]
            for k in ids:
                call("kitchen", "PUT", f"{OPS}/kitchen/tickets/{k}/status", json={"status": status})

        def serve(names, table):
            """One whole meal: ordered, cooked, served, and paid or put on a room bill."""
            o = order(names, table)
            clock.at += timedelta(minutes=rnd.randint(10, 20))
            tickets(o["id"], "served")
            clock.at += timedelta(minutes=rnd.randint(8, 20))
            if in_house and rnd.random() < 0.2:
                call("waiter", "POST", f"{OPS}/orders/{o['id']}/charge-room", json={"stay_id": rnd.choice(list(in_house))})
            else:
                o = call("waiter", "GET", f"{OPS}/orders/{o['id']}")
                call("waiter", "POST", f"{OPS}/orders/{o['id']}/pay", json={"payments": [{"method": method(), "amount": o["total"]}]})
            return o["id"]

        # ---- the month goes by
        last_paid = None
        for back in range(DAYS, -1, -1):
            day = today - timedelta(days=back)
            live = day == today

            def reached(hour, minute=0):
                """Has this moment come? (On the last day the story stops at the present.)"""
                if live and datetime.combine(day, time(hour, minute)) + timedelta(minutes=45) > finish:
                    return False
                clock.to(day, hour, minute)
                return True

            if day.weekday() == 6 and back != DAYS and reached(7, 30):  # Sunday: the week's shopping
                lines = [{"item_id": stock[n], "qty": round(o * 0.25, 1), "unit_cost": round(cost * rnd.uniform(0.95, 1.08))}
                         for n, (c, _, cost, o, _) in STOCK.items() if c != "Housekeeping"]
                total = sum(x["qty"] * x["unit_cost"] for x in lines)
                call("store", "POST", f"{OPS}/purchases", json={"supplier_id": suppliers[0], "invoice_no": f"SF-{1000 + back}", "paid": round(total * rnd.choice([1, 1, 0.5]), 2), "lines": lines})
            busy = 1 if day.weekday() in (4, 5) else 0
            for hour, menu, count in ((8, BREAKFAST, 1), (13, MEALS, 2 + busy), (19, MEALS, 2 + busy)):
                if hour == 13:
                    going = leaving.pop(day, [])
                    for i, (sid, room) in enumerate(going):
                        if live and i == 0:
                            continue  # one guest who still has to check out today, to show it
                        if reached(10, 20 + i):
                            check_out(sid, room)
                if hour == 19:
                    for i, (bid, room, g, n) in enumerate(arrivals.pop(day, [])):
                        if not live and reached(15, i):
                            check_in(room, g, n, bid)
                    for i in range(rnd.randint(1, 3) if not live else 0):
                        n = rnd.randint(1, 4)
                        room = free_room(day, n)
                        if room and reached(16, 10 * i):
                            taken[room] |= nights_of(day, n)
                            check_in(room, rnd.choice(GUESTS), n)
                for i in range(count):
                    if reached(hour, rnd.randint(0, 14) + 15 * i % 45):
                        last_paid = serve(rnd.sample(menu, rnd.randint(2, 4)), rnd.choice(tables)) or last_paid
            if back > 0 and reached(20, 45):
                book(day + timedelta(days=rnd.randint(1, 6)), rnd.randint(1, 4), rnd.choice(["website", "website", "website", "phone", "agent"]))

        # ---- and this is how the hotel looks right now
        clock.at = finish - timedelta(minutes=40)
        for room in rnd.sample([u for u in UNITS if day not in taken[u]], 1):
            call("reception", "POST", f"{OPS}/rooms/{units[room]}/status", json={"status": "cleaning"})
        book(today, 2, "phone")  # expected today
        for ahead, n, confirm in ((2, 2, False), (4, 3, False), (9, 2, False), (6, 2, True), (12, 4, True)):
            clock.at += timedelta(minutes=2)
            book(today + timedelta(days=ahead), n, confirm=confirm)
        clock.at = finish - timedelta(minutes=25)
        ready = order(["Chicken momo", "Dal bhat set", "Masala tea"], tables[1])
        clock.at += timedelta(minutes=8)
        cooking = order(["Grilled fish", "Paneer butter masala", "Fresh lime soda"], tables[4])
        clock.at += timedelta(minutes=6)
        tickets(ready["id"], "ready")
        tickets(cooking["id"], "cooking")
        order(["Chicken thukpa", "French fries", "Coffee"], tables[6])
        order(["Club sandwich", "Mango lassi"])
        clock.at += timedelta(minutes=3)
        call("reception", "POST", f"{OPS}/orders/{order(['Vegetable samosa'], tables[7], send=False)['id']}/void", json={"reason": "Guest changed their mind"})
        with SyncSession() as db:  # employees, salaries and two months of attendance
            clock.at = finish
            seed_demo(db)
        with sync_engine.connect() as c:
            c.exec_driver_sql("PRAGMA journal_mode=WAL")  # people can read while someone saves
    print("The sample hotel is ready.")


# ---------------------------------------------------------------- running it
def run(*command: str) -> None:
    subprocess.run([sys.executable, *command], cwd=BACKEND, check=True)


def hotel_date() -> str:
    """Today in the hotel's time zone, which may be another day than on the server."""
    return datetime.now(ZoneInfo(os.environ.get("HOTEL_TIMEZONE", "Asia/Kathmandu"))).date().isoformat()


def make_fresh() -> None:
    """Remove the demo's own files (only those) and build the sample hotel again."""
    marker = DATA / "made-on.txt"
    marker.unlink(missing_ok=True)
    for name in ("demo.db", "demo.db-wal", "demo.db-shm", "demo.db-journal"):
        (DATA / name).unlink(missing_ok=True)
    shutil.rmtree(DATA / "media", ignore_errors=True)
    print("Preparing the sample hotel. This takes about a minute…", flush=True)
    # Separate programs, so nothing used for filling the data (like the pretend clock) stays in the running system.
    run("-m", "alembic", "upgrade", "head")
    run("-m", "app.cli", "seed")
    run("-m", "app.demo", "--only-seed")
    marker.write_text(hotel_date(), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.demo", description="The ForthPOS demo")
    parser.add_argument("--host", default="127.0.0.1", help="0.0.0.0 lets other devices on the network open it")
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--fresh", action="store_true", help="start again with a new sample hotel")
    parser.add_argument("--keep", action="store_true", help="keep the data of an earlier day")
    parser.add_argument("--only-seed", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    prepare_environment()
    if args.only_seed:
        seed()
        return 0
    if not (Path(os.environ["FRONTEND_DIST"]) / "index.html").is_file():
        print("The website is not built yet. In the frontend folder run:  npx --yes npm@11 ci  and then  npm run build", file=sys.stderr)
        return 1
    marker = DATA / "made-on.txt"
    made = marker.read_text(encoding="utf-8").strip() if marker.exists() else ""
    if args.fresh or not made or (made != hotel_date() and not args.keep):
        make_fresh()

    site = f"http://localhost:{args.port}"
    if os.environ.get("ENVIRONMENT") != "production":
        print(f"\n  ForthPOS demo\n\n  Website      {site}\n  Admin login  {site}/admin\n  Staff login  {site}/staff\n")
        for kind, _, email in PEOPLE:
            print(f"  {kind:<10} {email:<26} {PASSWORD}")
        print("\n  Stop: press Ctrl + C\n", flush=True)
    import uvicorn

    uvicorn.run("app.main:app", host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
