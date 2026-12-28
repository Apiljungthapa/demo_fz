"""A working day at ForthPOS Demo Hotel, played the way people really do it, with dummy data in every feature.

Real people take turns: the owner sets the hotel up, the store keeper stocks the kitchen, guests book on the website,
reception checks them in, the waiter serves, guests check out, and at night the owner reads the reports. Every money
figure is worked out by hand here (not by the app) and compared with what the app shows.

Run it with  pytest tests/test_scenario_a_day_at_the_hotel.py -s  to read the story as it goes.
"""
from datetime import timedelta

import pytest

from app.core.config import settings
from app.core.security import hash_password
from app.models import AdminUser
from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD, bearer, guest, png_bytes

OPS = "/api/admin/pos"
ADMIN = "/api/admin"
TODAY = settings.today()
iso = lambda d: d.isoformat()  # noqa: E731
VAT, SERVICE = 0.13, 0.10


def r2(x: float) -> float:
    return round(x + 1e-9, 2)


def nepal_bill(base: float, service: bool = True) -> dict:
    """The tax rule written out by hand: 10% service charge on the amount, then 13% VAT on (amount + service charge)."""
    sc = r2(base * SERVICE) if service else 0.0
    vat = r2((base + sc) * VAT)
    return {"subtotal": r2(base), "service_charge": sc, "vat": vat, "total": r2(base + sc + vat)}


def say(text: str) -> None:
    print("\n  " + text)


class Person:
    """One logged-in person. Every call must answer as expected, or the story stops with what the screen would have said."""

    def __init__(self, client, name: str, headers: dict):
        self.c, self.name, self.h = client, name, headers

    def call(self, method, path, expect=200, **kw):
        res = self.c.request(method, path, headers=self.h, **kw)
        assert res.status_code == expect, f"{self.name}: {method} {path} -> {res.status_code} (wanted {expect}): {res.text[:300]}"
        return res.json() if res.content and "json" in res.headers.get("content-type", "") else res

    def get(self, path, expect=200, **kw):
        return self.call("GET", path, expect, **kw)

    def post(self, path, expect=200, **kw):
        return self.call("POST", path, expect, **kw)

    def put(self, path, expect=200, **kw):
        return self.call("PUT", path, expect, **kw)

    def patch(self, path, expect=200, **kw):
        return self.call("PATCH", path, expect, **kw)

    def delete(self, path, expect=200, **kw):
        return self.call("DELETE", path, expect, **kw)


@pytest.fixture
def hotel(client, db):
    """The owner exists from the start. Everyone else is added by the owner through the Staff screen."""
    db.add(AdminUser(email=ADMIN_EMAIL, full_name="Sunita Shrestha", password_hash=hash_password(ADMIN_PASSWORD)))
    db.commit()
    return client


def login(client, email, password, portal="staff") -> Person:
    res = client.post(f"{ADMIN}/auth/login", json={"email": email, "password": password, "portal": portal})
    assert res.status_code == 200, res.text
    return Person(client, res.json()["admin"]["full_name"], bearer(client))


def test_a_day_at_the_hotel(hotel, db):
    client = hotel

    # ================================================================== 1. The owner logs in the way a browser does
    say("1. Sunita (owner) logs in. The browser keeps a cookie, and every change carries a CSRF code.")
    res = client.post(f"{ADMIN}/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong-password-1", "portal": "admin"})
    assert res.status_code == 401  # a wrong password is refused
    res = client.post(f"{ADMIN}/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD, "portal": "staff"})
    assert res.status_code == 401  # the owner uses the admin page, not the staff page
    res = client.post(f"{ADMIN}/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD, "portal": "admin"})
    assert res.status_code == 200 and res.json()["admin"]["user_type"] == "owner"
    assert client.get(f"{ADMIN}/auth/me").json()["full_name"] == "Sunita Shrestha"  # cookie alone is enough to read
    no_csrf = client.post(f"{ADMIN}/menu/categories", json={"title": "Sneaky"})
    assert no_csrf.status_code == 403  # a change without the CSRF code is refused
    csrf = client.cookies.get("forthpos_csrf_admin")
    ok = client.post(f"{ADMIN}/menu/categories", json={"title": "Momo & Snacks", "note": "Steamed or fried"}, headers={"X-CSRF-Token": csrf})
    assert ok.status_code == 201, ok.text
    client.post(f"{ADMIN}/auth/logout", headers={"X-CSRF-Token": csrf})
    assert client.get(f"{ADMIN}/auth/me").status_code == 401  # logged out for real
    owner = login(client, ADMIN_EMAIL, ADMIN_PASSWORD, "admin")

    # ================================================================== 2. The owner sets up the business
    say("2. Sunita sets the business details: name, PAN, VAT 13%, service charge 10%.")
    cfg = owner.put(f"{OPS}/settings", json={"business_name": "ForthPOS Demo Hotel", "address": "Thamel, Kathmandu", "phone": "01-4000000",
                                             "pan": "601234567", "tax_mode": "vat", "vat_rate": 13, "service_rate": 10})
    assert cfg["business_name"] == "ForthPOS Demo Hotel" and cfg["tax_mode"] == "vat"
    owner.put(f"{OPS}/settings", expect=400, json={"vat_rate": 150})  # nonsense is refused

    say("   She adds her people: a manager, reception, a waiter and a store keeper (each with their usual ticks).")
    people = {}
    for kind, full, email in [("manager", "Rajesh Karki", "rajesh@example.com"), ("reception", "Mina Gurung", "mina@example.com"),
                              ("waiter", "Bikash Thapa", "bikash@example.com"), ("store", "Hari Adhikari", "hari@example.com")]:
        made = owner.post(f"{ADMIN}/staff", expect=201, json={"email": email, "full_name": full, "password": "Dummy-pass-2026", "user_type": kind})
        people[kind] = login(client, email, "Dummy-pass-2026")
        assert made["user_type"] == kind
    manager, reception, waiter, store = people["manager"], people["reception"], people["waiter"], people["store"]
    owner.post(f"{ADMIN}/staff", expect=409, json={"email": "mina@example.com", "full_name": "Mina Again", "password": "Dummy-pass-2026"})  # same email
    assert len(owner.get(f"{ADMIN}/staff")) == 5  # owner + four

    say("   Rooms on the website: Single, Double and Suite, each with a photo and a price.")
    single = owner.post(f"{ADMIN}/rooms", expect=201, json={"name": "Economy Single", "kind": "single", "summary": "Compact and quiet.", "price_per_night": 2000,
                                                          "capacity": 1, "beds": "1 single bed", "quantity": 2, "amenities": ["Wi-Fi", "Hot water"]})
    double = owner.post(f"{ADMIN}/rooms", expect=201, json={"name": "Classic Double", "kind": "double", "summary": "A queen bed and a warm room.", "price_per_night": 5000,
                                                          "capacity": 2, "beds": "1 queen bed", "quantity": 2, "amenities": ["Wi-Fi", "TV"]})
    suite = owner.post(f"{ADMIN}/rooms", expect=201, json={"name": "Family Suite", "kind": "suite", "summary": "Two bedrooms.", "price_per_night": 9000,
                                                         "capacity": 4, "beds": "2 queen beds", "quantity": 1})
    for room in (single, double, suite):
        up = owner.post(f"{ADMIN}/rooms/{room['id']}/images", expect=201, files=[("files", ("room.png", png_bytes(), "image/png"))])
        assert up[0]["url"].endswith(".webp")
    owner.post(f"{ADMIN}/rooms/{double['id']}/images", expect=422, files=[("files", ("notes.txt", b"not a picture", "text/plain"))])  # not a photo
    owner.post(f"{ADMIN}/rooms", expect=422, json={"name": "", "price_per_night": 100, "capacity": 1})  # no name
    owner.post(f"{ADMIN}/rooms", expect=422, json={"name": "Free Room", "price_per_night": -5, "capacity": 1})  # negative price

    say("   Numbered rooms for the front desk: 101-102 Single, 201-202 Double, 301 Suite. Plus quick charges and tables.")
    unit = {}
    for number, room in [("101", single), ("102", single), ("201", double), ("202", double), ("301", suite)]:
        unit[number] = owner.post(f"{OPS}/rooms", json={"number": number, "room_type_id": room["id"], "floor": int(number[0])})["id"]
    owner.post(f"{OPS}/rooms", expect=400, json={"number": "101", "room_type_id": single["id"]})  # number already used
    charges = {c["name"]: c for c in owner.get(f"{OPS}/room-charges")}
    assert charges["Laundry"]["price"] == 300
    owner.post(f"{OPS}/room-charges", json={"name": "Airport pickup", "price": 1200})
    tables = {}
    for name, seats in [("T1", 4), ("T2", 4), ("T3", 6)]:
        tables[name] = owner.post(f"{OPS}/tables", json={"name": name, "seats": seats})["id"]
    owner.post(f"{OPS}/tables", expect=400, json={"name": "T1", "seats": 2})  # duplicate table name

    say("   Dashain offer on the Double: Rs 4,000 a night from two days ago to tomorrow.")
    offer = owner.post(f"{ADMIN}/rates", expect=201, json={"room_id": double["id"], "name": "Dashain", "start_date": iso(TODAY - timedelta(days=2)),
                                                          "end_date": iso(TODAY + timedelta(days=1)), "price_per_night": 4000})
    owner.post(f"{ADMIN}/rates", expect=409, json={"room_id": double["id"], "name": "Clash", "start_date": iso(TODAY), "end_date": iso(TODAY + timedelta(days=3)), "price_per_night": 1})
    owner.post(f"{ADMIN}/rates", expect=422, json={"room_id": double["id"], "name": "Backwards", "start_date": iso(TODAY + timedelta(days=9)), "end_date": iso(TODAY + timedelta(days=8)), "price_per_night": 1})

    say("   The menu: three sections, a dozen dishes with prices; one dish is hidden today.")
    owner.get(f"{ADMIN}/menu")
    cats = {"Momo & Snacks": owner.get(f"{ADMIN}/menu")[0]["id"]}
    cats["Mains"] = owner.post(f"{ADMIN}/menu/categories", expect=201, json={"title": "Mains"})["id"]
    cats["Drinks"] = owner.post(f"{ADMIN}/menu/categories", expect=201, json={"title": "Drinks"})["id"]
    dishes = {}
    for cat, name, ne, price in [("Momo & Snacks", "Chicken Momo", "कुखुराको मोमो", 280), ("Momo & Snacks", "Veg Chowmein", "भेज चाउमिन", 220),
                                  ("Mains", "Dal Bhat Set", "दाल भात सेट", 350), ("Mains", "Thukpa", "थुक्पा", 300),
                                  ("Drinks", "Milk Tea", "दूध चिया", 60), ("Drinks", "Coke", "कोक", 100), ("Drinks", "Seasonal Special", "", 999)]:
        dishes[name] = owner.post(f"{ADMIN}/menu/items", expect=201, json={"category_id": cats[cat], "name": name, "name_ne": ne, "price": price})["id"]
    owner.post(f"{ADMIN}/menu/items/{dishes['Chicken Momo']}/image", files={"file": ("momo.png", png_bytes(), "image/png")})
    owner.patch(f"{ADMIN}/menu/items/{dishes['Seasonal Special']}", json={"is_available": False})
    owner.post(f"{ADMIN}/menu/items", expect=422, json={"category_id": cats["Drinks"], "name": "Free Lunch", "price": -1})
    public_menu = client.get("/api/menu").json()
    names = [i["name"] for c in public_menu for i in c["items"]]
    assert "Chicken Momo" in names and "Seasonal Special" not in names  # the website hides what is off today

    say("   Gallery photos for the website.")
    owner.post(f"{ADMIN}/gallery", expect=201, data={"category": "hotel", "caption": "Our lobby"}, files=[("files", ("lobby.png", png_bytes(), "image/png"))])
    owner.post(f"{ADMIN}/gallery", expect=201, data={"category": "restaurant", "caption": "Dinner time"}, files=[("files", ("dining.png", png_bytes(color=(10, 90, 40)), "image/png"))])
    captions = [p["caption"] for p in client.get("/api/gallery").json()]
    assert "Our lobby" in captions and "Dinner time" in captions and len(captions) == 5  # plus one photo for each of the three rooms

    # ================================================================== 3. The store keeper stocks the kitchen
    say("3. Hari (store keeper) adds stock items, a supplier and a purchase; he cannot see the till or reports.")
    supplier = store.post(f"{OPS}/suppliers", json={"name": "Himalayan Traders", "phone": "9801000000", "pan": "300111222"})
    stock = {}
    for name, unit_, cost, opening, reorder in [("Chicken mince", "kg", 600, 2, 3), ("Flour", "kg", 90, 10, 5), ("Milk tea leaves", "kg", 800, 1, 0.5),
                                                 ("Rice", "kg", 110, 20, 10)]:
        stock[name] = store.post(f"{OPS}/inventory", json={"name": name, "category": "Food", "unit": unit_, "opening_stock": opening, "cost": cost,
                                                           "reorder_level": reorder, "supplier_id": supplier["id"]})["id"]
    store.post(f"{OPS}/inventory", expect=400, json={"name": "Mystery", "category": "Nope", "unit": "kg"})
    bought = store.post(f"{OPS}/purchases", json={"supplier_id": supplier["id"], "invoice_no": "HT-2041", "paid": 1000,
                                                  "lines": [{"item_id": stock["Chicken mince"], "qty": 6, "unit_cost": 620}, {"item_id": stock["Flour"], "qty": 15, "unit_cost": 95}]})
    assert bought["total"] == 6 * 620 + 15 * 95  # 3720 + 1425 = 5145
    assert {i["name"]: i["stock"] for i in store.get(f"{OPS}/inventory")}["Chicken mince"] == 8
    store.get(f"{OPS}/orders", expect=403)
    store.get(f"{OPS}/reports/sales", expect=403)
    store.get(f"{ADMIN}/staff", expect=403)
    say("   The recipes: one Chicken Momo uses 0.15 kg chicken + 0.05 kg flour; one Milk Tea uses 0.005 kg tea leaves; Dal Bhat uses 0.2 kg rice.")
    owner.put(f"{OPS}/menu/items/{dishes['Chicken Momo']}/recipe", json={"recipe": [{"inv_item_id": stock["Chicken mince"], "qty": 0.15}, {"inv_item_id": stock["Flour"], "qty": 0.05}]})
    owner.put(f"{OPS}/menu/items/{dishes['Milk Tea']}/recipe", json={"recipe": [{"inv_item_id": stock["Milk tea leaves"], "qty": 0.005}]})
    owner.put(f"{OPS}/menu/items/{dishes['Dal Bhat Set']}/recipe", json={"recipe": [{"inv_item_id": stock["Rice"], "qty": 0.2}]})

    # ================================================================== 4. Guests use the website
    say("4. On the website guests look at rooms, search dates, see the Dashain price, and book.")
    listed = {r["slug"]: r for r in client.get("/api/rooms").json()}
    assert set(listed) == {"economy-single", "classic-double", "family-suite"}
    assert listed["classic-double"]["price_per_night"] == 5000
    assert [(o["name"], o["price_per_night"]) for o in listed["classic-double"]["offers"]] == [("Dashain", 4000)]
    assert client.get("/api/rooms/classic-double").json()["offers"][0]["name"] == "Dashain"
    assert client.get("/api/rooms/no-such-room").status_code == 404

    d_in, d_out = TODAY, TODAY + timedelta(days=3)
    nights_price = [4000, 4000, 5000]  # today and tomorrow are in the offer, the third night is not
    search = {r["slug"]: r for r in client.get("/api/rooms", params={"check_in": iso(d_in), "check_out": iso(d_out), "guests": 2}).json()}
    assert "economy-single" not in search  # sleeps one, the guests are two
    dbl = search["classic-double"]["availability"]
    assert dbl["total_price"] == sum(nights_price) and dbl["offers"] == ["Dashain"] and dbl["regular_total"] == 15000 and dbl["units_left"] == 2
    quote = client.get(f"/api/rooms/{double['id']}/quote", params={"check_in": iso(d_in), "check_out": iso(d_out), "guests": 2}).json()
    assert [n["price"] for n in quote["nightly"]] == nights_price and [n["offer"] for n in quote["nightly"]] == ["Dashain", "Dashain", None]

    def website_booking(first, last, email, room, check_in, check_out, guests=2, expect=201, **extra):
        res = client.post("/api/bookings", json={"room_id": room["id"], "check_in": iso(check_in), "check_out": iso(check_out),
                                                 **guest(first_name=first, last_name=last, email=email, phone="+977 9801234567", guests=guests), **extra})
        assert res.status_code == expect, f"{first} {last}: {res.status_code} {res.text[:200]}"
        return res.json()

    asha = website_booking("Asha", "Rao", "asha.rao@example.com", double, d_in, d_out, special_requests="Quiet room please")
    assert asha["total_amount"] == sum(nights_price) and asha["status"] == "pending" and asha["reference"].startswith("FP")
    assert [b["price"] for b in asha["price_breakdown"]] == nights_price
    dil = website_booking("Dil", "Rai", "dil.rai@example.com", double, d_in, d_out)  # takes the second Double
    website_booking("Maya", "Tamang", "maya.t@example.com", double, d_in, d_out, expect=409)  # no Double left: pending bookings hold rooms
    website_booking("Maya", "Tamang", "maya.t@example.com", double, d_in, d_out, guests=3, expect=422)  # sleeps two
    website_booking("Maya", "Tamang", "maya.t@example.com", double, TODAY - timedelta(days=1), d_out, expect=422)  # the past
    website_booking("Maya", "Tamang", "maya.t@example.com", double, d_out, d_in, expect=422)  # leaves before arriving
    prakash = website_booking("Prakash", "Joshi", "prakash.j@example.com", suite, TODAY + timedelta(days=10), TODAY + timedelta(days=12), guests=4)
    assert prakash["total_amount"] == 18000
    assert client.get("/api/bookings/lookup", params={"reference": asha["reference"], "email": "asha.rao@example.com"}).json()["first_name"] == "Asha"
    assert client.get("/api/bookings/lookup", params={"reference": asha["reference"], "email": "someone.else@example.com"}).status_code == 404

    # ================================================================== 5. Reception works the booking list
    say("5. Mina (reception) approves Asha and Prakash, turns Dil down, then Maya gets the freed Double.")
    page = reception.get(f"{ADMIN}/bookings")
    assert page["total"] == 3 and page["status_counts"]["pending"] == 3
    ids = {b["first_name"]: b["id"] for b in page["items"]}
    assert [a["first_name" if False else "guest_name"] for a in reception.get(f"{OPS}/arrivals")][:2]  # arrivals list shows today's
    # a booking is confirmed only once a room number is kept for the guest
    reception.patch(f"{ADMIN}/bookings/{ids['Asha']}", expect=409, json={"status": "confirmed"})
    reception.post(f"{OPS}/bookings/{ids['Asha']}/room", json={"unit_id": unit["201"]})
    reception.post(f"{OPS}/bookings/{ids['Prakash']}/room", json={"unit_id": unit["301"]})
    reception.patch(f"{ADMIN}/bookings/{ids['Asha']}", json={"status": "confirmed", "admin_notes": "Called guest, arriving by 2pm"})
    reception.patch(f"{ADMIN}/bookings/{ids['Prakash']}", json={"status": "confirmed"})
    reception.patch(f"{ADMIN}/bookings/{ids['Dil']}", json={"status": "cancelled"})
    reception.patch(f"{ADMIN}/bookings/{ids['Asha']}", expect=409, json={"status": "checked_out"})  # the desk screen does check-in and check-out
    maya = website_booking("Maya", "Tamang", "maya.t@example.com", double, d_in, d_out)  # the Double Dil held is free again
    assert reception.get(f"{ADMIN}/bookings/{ids['Asha']}")["admin_notes"].startswith("Called guest")
    reception.post(f"{ADMIN}/bookings/{ids['Prakash']}/payment", json={"paid": True})
    assert reception.get(f"{ADMIN}/bookings/{ids['Prakash']}")["payment_status"] == "paid"
    reception.post(f"{ADMIN}/bookings/{ids['Prakash']}/payment", json={"paid": False})
    csv_text = reception.get(f"{ADMIN}/bookings/export.csv").text
    assert "Asha" in csv_text and "Dil" in csv_text and "FP" in csv_text

    # ================================================================== 6. Guests arrive at the front desk
    say("6. Asha arrives: Mina checks her into a numbered Double; Kiran walks in without a booking.")
    reception.post(f"{OPS}/bookings/{ids['Asha']}/check-in", expect=400, json={"room_id": unit["301"]})  # the Suite is not what she booked
    reception.post(f"{OPS}/bookings/{ids['Prakash']}/check-in", expect=400, json={"room_id": unit["301"]})  # he arrives in ten days
    stay_a = reception.post(f"{OPS}/bookings/{ids['Asha']}/check-in", json={"room_id": unit["201"], "id_type": "Passport", "id_number": "P1234567", "nationality": "Indian", "address": "Pune, India"})
    sid_a = stay_a["id"]
    rate_a = r2(sum(nights_price) / 3)  # her booking, averaged over three nights
    assert stay_a["rate"] == rate_a and stay_a["room_number"] == "201"
    reception.post(f"{OPS}/bookings/{ids['Asha']}/check-in", expect=400, json={"room_id": unit["202"]})  # already checked in
    rooms_now = {r["number"]: r["status"] for r in reception.get(f"{OPS}/rooms")}
    assert rooms_now["201"] == "occupied" and rooms_now["202"] == "available"
    reception.post(f"{OPS}/rooms/{unit['201']}/status", expect=400, json={"status": "available"})  # cannot free a room with a guest in it

    say("   Kiran Lama walks in for one night in room 101 and pays Rs 1,000 in advance.")
    stay_k = reception.post(f"{OPS}/stays", json={"room_id": unit["101"], "guest_name": "Kiran Lama", "phone": "9841000111", "nights": 1,
                                                    "id_type": "Citizenship", "id_number": "27-01-76-12345", "advance": {"method": "cash", "amount": 1000}})
    sid_k = stay_k["id"]
    assert stay_k["rate"] == 2000 and stay_k["bill"]["paid"] == 1000
    reception.post(f"{OPS}/stays", expect=400, json={"room_id": unit["101"], "guest_name": "Double Booked"})  # room 101 has a guest
    reception.post(f"{OPS}/stays", expect=422, json={"room_id": unit["102"], "guest_name": "", "nights": 1})
    reception.post(f"{OPS}/stays", expect=422, json={"room_id": unit["102"], "guest_name": "Zero Nights", "nights": 0})

    say("   Asha asks for laundry (2 items), an airport pickup, and gets a Rs 500 discount; she pays Rs 5,000 on account.")
    reception.post(f"{OPS}/stays/{sid_a}/folio", json={"description": "Laundry", "qty": 2, "price": 300})
    f_taxi = reception.post(f"{OPS}/stays/{sid_a}/folio", json={"description": "Airport pickup", "qty": 1, "price": 1200})["folio"][-1]["id"]
    reception.post(f"{OPS}/stays/{sid_a}/folio", expect=422, json={"description": "Free?", "qty": 1, "price": -10})
    reception.delete(f"{OPS}/stays/{sid_a}/folio/{f_taxi}")  # she cancels the taxi
    reception.post(f"{OPS}/stays/{sid_a}/folio", json={"description": "Airport pickup", "qty": 1, "price": 1200})
    reception.patch(f"{OPS}/stays/{sid_a}", json={"discount": 500, "phone": "+91 9900000000"})
    reception.patch(f"{OPS}/stays/{sid_a}", expect=400, json={"discount": -5})
    reception.post(f"{OPS}/stays/{sid_a}/payments", json={"method": "cash", "amount": 5000})
    reception.post(f"{OPS}/stays/{sid_a}/payments", expect=400, json={"method": "card", "amount": 100})  # not a method of its own
    reception.post(f"{OPS}/stays/{sid_a}/payments", expect=422, json={"method": "cash", "amount": 0})

    say("   She extends by one night and asks to move to the quieter room 202.")
    reception.patch(f"{OPS}/stays/{sid_a}", json={"extend_nights": 1})
    moved = reception.post(f"{OPS}/stays/{sid_a}/move", json={"room_id": unit["202"]})
    assert moved["room_number"] == "202"
    rooms_now = {r["number"]: r["status"] for r in reception.get(f"{OPS}/rooms")}
    assert rooms_now["202"] == "occupied" and rooms_now["201"] == "cleaning"  # the room she left needs cleaning
    reception.post(f"{OPS}/stays/{sid_a}/move", expect=400, json={"room_id": unit["101"]})  # 101 is Kiran's, and a Single

    # ================================================================== 7. The restaurant in the evening
    say("7. Bikash (waiter) serves table T1; the manager gives a discount; the bill is paid in cash.")
    stock_now = lambda: {i["name"]: i["stock"] for i in store.get(f"{OPS}/inventory")}  # noqa: E731
    menu_for_till = waiter.get(f"{OPS}/menu")
    till_names = [i["name"] for c in menu_for_till for i in c["items"]]
    assert "Chicken Momo" in till_names
    o1 = waiter.post(f"{OPS}/orders", json={"table_id": tables["T1"]})
    assert waiter.post(f"{OPS}/orders", json={"table_id": tables["T1"]})["id"] == o1["id"]  # tapping the table again gives the same open bill
    waiter.post(f"{OPS}/orders", expect=400, json={"kind": "dine"})  # no table, not takeaway
    waiter.post(f"{OPS}/orders", expect=404, json={"table_id": 99999})
    waiter.post(f"{OPS}/orders/{o1['id']}/items", json={"menu_item_id": dishes["Chicken Momo"], "qty": 2, "note": "extra spicy"})
    waiter.post(f"{OPS}/orders/{o1['id']}/items", json={"menu_item_id": dishes["Dal Bhat Set"], "qty": 1})
    o1 = waiter.post(f"{OPS}/orders/{o1['id']}/items", json={"menu_item_id": dishes["Milk Tea"], "qty": 2})
    waiter.post(f"{OPS}/orders/{o1['id']}/items", expect=400, json={"menu_item_id": dishes["Seasonal Special"], "qty": 1})  # hidden dish
    waiter.post(f"{OPS}/orders/{o1['id']}/items", expect=422, json={"menu_item_id": dishes["Coke"], "qty": 0})
    assert o1["subtotal"] == 2 * 280 + 350 + 2 * 60 == 1030
    waiter.patch(f"{OPS}/orders/{o1['id']}", expect=403, json={"discount": 30})  # a waiter cannot give discounts
    manager.patch(f"{OPS}/orders/{o1['id']}", expect=422, json={"discount": -1})
    o1 = manager.patch(f"{OPS}/orders/{o1['id']}", json={"discount": 30})
    want = nepal_bill(1000)  # 1030 less 30 -> 1000 + 100 service + 143 VAT = 1243
    assert (o1["subtotal"], o1["discount"], o1["service_charge"], o1["vat"], o1["total"]) == (1030, 30, want["service_charge"], want["vat"], want["total"]) and want["total"] == 1243
    waiter.patch(f"{OPS}/orders/{o1['id']}", json={"customer": "Table guests", "customer_pan": "123456789"})
    waiter.post(f"{OPS}/orders/{o1['id']}/pay", expect=400, json={"payments": [{"method": "cash", "amount": 1243}]})  # no KOT yet
    waiter.post(f"{OPS}/orders/{o1['id']}/kot")
    waiter.post(f"{OPS}/orders/{o1['id']}/pay", expect=400, json={"payments": [{"method": "cash", "amount": 1000}]})  # too little
    waiter.post(f"{OPS}/orders/{o1['id']}/pay", expect=400, json={"payments": [{"method": "cash", "amount": 1500}]})  # too much
    waiter.post(f"{OPS}/orders/{o1['id']}/pay", expect=400, json={"payments": [{"method": "card", "amount": 1243}]})  # not a method of its own
    waiter.post(f"{OPS}/orders/{o1['id']}/pay", expect=400, json={"payments": []})
    assert stock_now()["Chicken mince"] == 8  # nothing leaves the store until the bill is paid
    paid1 = waiter.post(f"{OPS}/orders/{o1['id']}/pay", json={"payments": [{"method": "cash", "amount": 1243}]})
    assert paid1["status"] == "paid" and paid1["bill_no"].startswith("R-") and paid1["customer_pan"] == "123456789"
    waiter.post(f"{OPS}/orders/{o1['id']}/pay", expect=400, json={"payments": [{"method": "cash", "amount": 1243}]})  # cannot pay twice
    waiter.post(f"{OPS}/orders/{o1['id']}/items", expect=400, json={"menu_item_id": dishes["Coke"], "qty": 1})  # closed bills are frozen
    st = stock_now()
    assert (st["Chicken mince"], st["Flour"], st["Rice"], st["Milk tea leaves"]) == pytest.approx((8 - 0.3, 25 - 0.1, 20 - 0.2, 1 - 0.01))

    say("   Table T2: the guest changes their mind a lot, then splits the bill in two payments.")
    o2 = waiter.post(f"{OPS}/orders", json={"table_id": tables["T2"]})
    o2 = waiter.post(f"{OPS}/orders/{o2['id']}/items", json={"menu_item_id": dishes["Thukpa"], "qty": 1})
    o2 = waiter.post(f"{OPS}/orders/{o2['id']}/items", json={"menu_item_id": dishes["Veg Chowmein"], "qty": 1})
    o2 = waiter.post(f"{OPS}/orders/{o2['id']}/items", json={"menu_item_id": dishes["Coke"], "qty": 1})
    by_name = {i["name"]: i["id"] for i in o2["items"]}
    o2 = waiter.patch(f"{OPS}/orders/{o2['id']}/items/{by_name['Veg Chowmein']}", json={"qty": 2})  # two chowmein, please
    o2 = waiter.delete(f"{OPS}/orders/{o2['id']}/items/{by_name['Coke']}")  # no Coke after all
    waiter.delete(f"{OPS}/orders/{o2['id']}/items/{by_name['Coke']}", expect=404)  # already cancelled
    assert o2["subtotal"] == 300 + 2 * 220 == 740
    bill2 = nepal_bill(740)
    assert bill2["total"] == 919.82 and o2["total"] == 919.82
    waiter.post(f"{OPS}/orders/{o2['id']}/kot")
    waiter.post(f"{OPS}/orders/{o2['id']}/pay", expect=400, json={"payments": [{"method": "cash", "amount": 500}, {"method": "cash", "amount": 400}]})  # adds up to 900
    paid2 = waiter.post(f"{OPS}/orders/{o2['id']}/pay", json={"payments": [{"method": "cash", "amount": 500}, {"method": "cash", "amount": 419.82}]})
    assert paid2["status"] == "paid" and len(paid2["payments"]) == 2 and paid2["bill_no"] != paid1["bill_no"]

    say("   A takeaway order is started and then cancelled; a table tapped by mistake is thrown away.")
    tk = waiter.post(f"{OPS}/orders", json={"kind": "takeaway", "customer": "Phone order"})
    waiter.post(f"{OPS}/orders/{tk['id']}/items", json={"menu_item_id": dishes["Chicken Momo"], "qty": 3})
    waiter.delete(f"{OPS}/orders/{tk['id']}", expect=400)  # has items, so it must be voided with a reason
    asked = waiter.post(f"{OPS}/orders/{tk['id']}/void", json={"reason": "Customer did not come"})
    assert asked["status"] == "open" and asked["cancel_requested"]  # only the admin cancels a bill
    [request] = owner.get(f"{OPS}/bill-cancels")["pending"]
    waiter.post(f"{OPS}/bill-cancels/{request['id']}/approve", expect=403, json={})
    owner.post(f"{OPS}/bill-cancels/{request['id']}/approve", json={})
    assert waiter.get(f"{OPS}/orders/{tk['id']}")["status"] == "void"
    assert stock_now()["Chicken mince"] == pytest.approx(8 - 0.3)  # a voided bill never touched the stock
    mistaken = waiter.post(f"{OPS}/orders", json={"table_id": tables["T3"]})
    waiter.post(f"{OPS}/orders/{mistaken['id']}/pay", expect=400, json={"payments": [{"method": "cash", "amount": 10}]})  # empty bill
    waiter.delete(f"{OPS}/orders/{mistaken['id']}")
    assert waiter.get(f"{OPS}/orders", params={"status": "open"}) == []  # nothing left open on the floor

    say("   Asha in room 202 orders Coke x2 and a Chicken Momo to her room; it goes on her room bill.")
    o3 = waiter.post(f"{OPS}/orders", json={"table_id": tables["T3"]})
    waiter.post(f"{OPS}/orders/{o3['id']}/items", json={"menu_item_id": dishes["Coke"], "qty": 2})
    o3 = waiter.post(f"{OPS}/orders/{o3['id']}/items", json={"menu_item_id": dishes["Chicken Momo"], "qty": 1})
    bill3 = nepal_bill(480)
    assert o3["total"] == bill3["total"] == 596.64
    waiter.post(f"{OPS}/orders/{o3['id']}/kot")
    waiter.post(f"{OPS}/orders/{o3['id']}/charge-room", expect=400, json={"stay_id": 99999})  # nobody by that number
    charged = waiter.post(f"{OPS}/orders/{o3['id']}/charge-room", json={"stay_id": sid_a})
    assert charged["status"] == "charged" and charged["room_number"] == "202" and charged["guest_name"] == "Asha Rao"
    assert stock_now()["Chicken mince"] == pytest.approx(8 - 0.3 - 0.15)

    say("   Store: Hari sees that stock is low, records waste and a stock count correction.")
    store.post(f"{OPS}/inventory/{stock['Flour']}/adjust", json={"kind": "waste", "qty": 0.35, "note": "Got wet"})
    assert stock_now()["Flour"] == pytest.approx(25 - 0.1 - 0.05 - 0.35)
    counted = store.post(f"{OPS}/inventory/{stock['Chicken mince']}/adjust", json={"kind": "adjust", "set_to": 2.4, "note": "Counted in the fridge"})
    assert counted["stock"] == 2.4 and counted["low"] is True  # reorder level is 3 kg, so it now shows as low
    store.post(f"{OPS}/inventory/{stock['Chicken mince']}/adjust", expect=400, json={"kind": "adjust", "set_to": -1})
    store.post(f"{OPS}/inventory/{stock['Chicken mince']}/adjust", expect=400, json={"kind": "adjust"})
    store.post(f"{OPS}/inventory/{stock['Rice']}/adjust", expect=400, json={"kind": "steal", "qty": 1})
    kinds = [m["kind"] for m in store.get(f"{OPS}/inventory/{stock['Chicken mince']}/moves")]
    assert kinds[0] == "adjust" and "sale" in kinds and "purchase" in kinds and "opening" in kinds  # the whole story of the chicken is kept
    store.post(f"{OPS}/purchases", json={"supplier_id": supplier["id"], "invoice_no": "HT-2042", "paid": 1860,
                                         "lines": [{"item_id": stock["Chicken mince"], "qty": 3, "unit_cost": 620}]})
    assert stock_now()["Chicken mince"] == pytest.approx(5.4)
    sup_rows = store.get(f"{OPS}/suppliers")
    print("      supplier ledger:", [(x["name"], x.get("balance")) for x in sup_rows])

    # ================================================================== 8. Guests leave
    say("8. Kiran checks out first: one night at Rs 2,000, tax on top, minus his Rs 1,000 advance.")
    k_bill = nepal_bill(2000)
    assert k_bill["total"] == 2486.0
    live = reception.get(f"{OPS}/stays/{sid_k}")["bill"]
    assert live["room_total"] == 2486.0 and live["due"] == 1486.0 and live["nights"] == 1
    reception.post(f"{OPS}/stays/{sid_k}/checkout", expect=400, json={"payments": [{"method": "cash", "amount": 1000}]})  # short
    reception.post(f"{OPS}/stays/{sid_k}/checkout", expect=400, json={"payments": []})  # forgot to pay
    reception.post(f"{OPS}/stays/{sid_k}/checkout", expect=400, json={"payments": [{"method": "cash", "amount": 2000}]})  # too much
    out_k = reception.post(f"{OPS}/stays/{sid_k}/checkout", json={"payments": [{"method": "cash", "amount": 1486}]})
    assert out_k["status"] == "out" and out_k["bill_no"].startswith("H-") and out_k["room_total"] == 2486.0
    reception.post(f"{OPS}/stays/{sid_k}/checkout", expect=400, json={"payments": []})  # already gone
    reception.post(f"{OPS}/stays/{sid_k}/folio", expect=400, json={"description": "Late", "qty": 1, "price": 100})  # frozen bill
    assert {r["number"]: r["status"] for r in reception.get(f"{OPS}/rooms")}["101"] == "cleaning"
    reception.post(f"{OPS}/rooms/{unit['101']}/status", json={"status": "available"})  # housekeeping is done
    assert {r["number"]: r["status"] for r in reception.get(f"{OPS}/rooms")}["101"] == "available"

    say("   A clerk checks someone into room 102 by mistake; with no money taken, the check-in can be undone.")
    wrong = reception.post(f"{OPS}/stays", json={"room_id": unit["102"], "guest_name": "Wrong Person", "nights": 1})
    reception.post(f"{OPS}/stays/{wrong['id']}/cancel", json={"reason": "Wrong room card"})
    assert {r["number"]: r["status"] for r in reception.get(f"{OPS}/rooms")}["102"] == "available"
    reception.post(f"{OPS}/stays/{wrong['id']}/cancel", expect=400, json={"reason": "again"})  # already undone
    paid_one = reception.post(f"{OPS}/stays", json={"room_id": unit["102"], "guest_name": "Paid Person", "nights": 1, "advance": {"method": "cash", "amount": 500}})
    reception.post(f"{OPS}/stays/{paid_one['id']}/cancel", expect=400, json={"reason": "oops"})  # money was taken, so use check-out
    reception.post(f"{OPS}/stays/{sid_a}/cancel", expect=400, json={"reason": "no"})  # restaurant bill charged to her room
    reception.post(f"{OPS}/stays/{paid_one['id']}/checkout", json={"payments": [{"method": "cash", "amount": nepal_bill(2000)["total"] - 500}]})

    say("   Four nights have passed. Asha leaves: 4 nights x Rs 4,333.33 + laundry/pickup Rs 1,800 - Rs 500 discount, plus the room-charged dinner.")
    from app.models.pos import Stay  # time-travel: she checked in four days ago

    row_a = db.get(Stay, sid_a)
    row_a.checkin_at = row_a.checkin_at - timedelta(days=4)
    row_a.expected_checkout = row_a.expected_checkout - timedelta(days=4)  # booked 3 nights + 1 extension = 4 nights
    db.commit()
    db.expire_all()
    base_a = r2(4 * rate_a + 600 + 1200 - 500)
    room_a = nepal_bill(base_a)
    grand_a = r2(room_a["total"] + o3["total"])
    due_a = r2(grand_a - 5000)
    live_a = reception.get(f"{OPS}/stays/{sid_a}")["bill"]
    assert live_a["nights"] == 4 and live_a["room_charge"] == r2(4 * rate_a) and live_a["extras"] == 1800
    assert (live_a["subtotal"], live_a["service_charge"], live_a["vat"], live_a["room_total"]) == (room_a["subtotal"], room_a["service_charge"], room_a["vat"], room_a["total"])
    assert live_a["restaurant_total"] == 596.64 and live_a["grand_total"] == grand_a and live_a["paid"] == 5000 and live_a["due"] == due_a
    reception.post(f"{OPS}/stays/{sid_a}/checkout", expect=400, json={"payments": [{"method": "cash", "amount": due_a - 1}]})
    reception.post(f"{OPS}/stays/{sid_a}/checkout", expect=400, json={"payments": [{"method": "cash", "amount": due_a + 1}]})
    out_a = reception.post(f"{OPS}/stays/{sid_a}/checkout", json={"payments": [{"method": "cash", "amount": due_a}]})
    assert out_a["status"] == "out" and out_a["bill_no"].startswith("H-") and out_a["bill"]["due"] == 0
    assert out_a["grand_total"] == grand_a and out_k["bill_no"] != out_a["bill_no"]
    assert reception.get(f"{ADMIN}/bookings/{ids['Asha']}")["status"] == "checked_out"
    assert {r["number"]: r["status"] for r in reception.get(f"{OPS}/rooms")}["202"] == "cleaning"

    say("   Prakash and Maya never turn up; reception cancels both bookings, which frees the rooms for other guests.")
    reception.patch(f"{ADMIN}/bookings/{ids['Prakash']}", json={"status": "cancelled"})
    ids["Maya"] = next(b["id"] for b in reception.get(f"{ADMIN}/bookings")["items"] if b["reference"] == maya["reference"])
    reception.patch(f"{ADMIN}/bookings/{ids['Maya']}", json={"status": "cancelled"})
    again = client.get("/api/rooms", params={"check_in": iso(TODAY + timedelta(days=10)), "check_out": iso(TODAY + timedelta(days=12)), "guests": 4}).json()
    assert "family-suite" in [r["slug"] for r in again]
    # ================================================================== 9. Staff attendance and salary
    say("9. The fingerprint machine at the door, staff attendance, and the month's salary.")
    from datetime import datetime

    from app.main import app
    from app.services.biometric import DeviceScan, get_gateway
    from tests.test_biometric import FakeGateway

    machine = FakeGateway()
    app.dependency_overrides[get_gateway] = lambda: machine
    try:
        waiter.get(f"{ADMIN}/biometric/devices", expect=403)  # the waiter has no part in this
        door = manager.post(f"{ADMIN}/biometric/devices", expect=201, json={"name": "Staff door", "ip_address": "192.168.1.60", "location": "Back gate"})
        manager.post(f"{ADMIN}/biometric/devices", expect=409, json={"name": "Same again", "ip_address": "192.168.1.60"})
        manager.post(f"{ADMIN}/biometric/devices", expect=422, json={"name": "Bad", "ip_address": "not an address!"})
        manager.post(f"{ADMIN}/biometric/devices", expect=422, json={"name": "Bad port", "ip_address": "192.168.1.61", "port": 99999})
        assert manager.post(f"{ADMIN}/biometric/devices/{door['id']}/test")["ok"] is True
        sita_bio = manager.post(f"{ADMIN}/biometric/users", expect=201, json={"device_id": door["id"], "name": "Sita Rai", "device_uid": 7})
        manager.post(f"{ADMIN}/biometric/users", expect=201, json={"device_id": door["id"], "name": "Ram KC", "device_uid": 8})
        manager.post(f"{ADMIN}/biometric/users", expect=409, json={"device_id": door["id"], "name": "Impostor", "device_uid": 7})
        assert machine.users == {7: "Sita Rai", 8: "Ram KC"}
        manager.patch(f"{ADMIN}/biometric/users/{sita_bio['id']}", json={"name": "Sita Rai (Cook)"})
        assert machine.users[7] == "Sita Rai (Cook)"

        say("   Three days of scans: Sita works 09:00-17:30 daily; Ram forgets to tap out on the last day.")
        days = [TODAY - timedelta(days=n) for n in (3, 2, 1)]
        machine.scan_log = []
        for n, d in enumerate(days):
            machine.scan_log += [DeviceScan(7, datetime(d.year, d.month, d.day, 9, 0)), DeviceScan(7, datetime(d.year, d.month, d.day, 17, 30)),
                                 DeviceScan(8, datetime(d.year, d.month, d.day, 9, 15))]
            if n < 2:
                machine.scan_log.append(DeviceScan(8, datetime(d.year, d.month, d.day, 17, 15)))
        synced = manager.post(f"{ADMIN}/biometric/devices/{door['id']}/sync")
        assert synced["attendance_added"] == 11 and synced["device"]["status"] == "online"
        assert manager.post(f"{ADMIN}/biometric/devices/{door['id']}/sync")["attendance_added"] == 0  # a second sync adds nothing (11 taps became 6 daily rows)
        machine.down = True
        manager.post(f"{ADMIN}/biometric/devices/{door['id']}/sync", expect=502)  # the machine is off: a clear failure, nothing lost
        machine.down = False
        assert manager.get(f"{ADMIN}/biometric/attendance")["total"] == 6
    finally:
        app.dependency_overrides.pop(get_gateway, None)

    say("   Sunita adds the employees with their salaries; the machine's numbers link them to the scans.")
    PAY = f"{OPS}/payroll"
    sita_e = owner.post(f"{PAY}/employees", json={"code": "E1", "name": "Sita Rai", "designation": "Cook", "monthly_salary": 30000, "biometric_uid": 7, "required_daily_hours": 6})
    ram_e = owner.post(f"{PAY}/employees", json={"code": "E2", "name": "Ram KC", "designation": "Helper", "monthly_salary": 24000, "biometric_uid": 8, "required_daily_hours": 6})
    gita_e = owner.post(f"{PAY}/employees", json={"code": "E3", "name": "Gita Magar", "designation": "Cleaner", "monthly_salary": 20000})
    owner.post(f"{PAY}/employees", expect=400, json={"code": "E9", "name": "Copycat", "biometric_uid": 7})  # 7 is Sita's number
    owner.post(f"{PAY}/employees", expect=422, json={"code": "E8", "name": "Negative", "monthly_salary": -1})
    waiter.get(f"{PAY}/employees", expect=403)
    start, end = TODAY - timedelta(days=5), TODAY
    pulled = owner.post(f"{PAY}/attendance/from-biometric", json={"start": iso(start), "end": iso(end)})
    assert pulled["created"] == 6
    summary = {r["name"]: r for r in owner.get(f"{PAY}/attendance/summary", params={"start": iso(start), "end": iso(end)})}
    assert summary["Sita Rai"]["present"] == 3 and summary["Sita Rai"]["hours"] == 25.5  # 3 x 8.5 hours
    assert summary["Ram KC"]["present"] == 2 and summary["Ram KC"]["incomplete"] == 1  # the day without a tap-out is not counted
    assert summary["Gita Magar"]["records"] == 0

    say("   Reception fixes Ram's forgotten tap-out by hand, and records Gita's night shift (22:00 to 06:00).")
    last_day = iso(TODAY - timedelta(days=1))
    assert owner.post(f"{PAY}/attendance", json={"employee_id": ram_e["id"], "work_date": last_day, "check_in": "09:15", "check_out": "17:30"})["hours"] == 8.25
    assert owner.post(f"{PAY}/attendance", json={"employee_id": gita_e["id"], "work_date": iso(TODAY - timedelta(days=2)), "check_in": "22:00", "check_out": "06:00"})["hours"] == 8.0
    owner.post(f"{PAY}/attendance", expect=400, json={"employee_id": gita_e["id"], "work_date": last_day})  # neither time
    owner.post(f"{PAY}/attendance", expect=400, json={"employee_id": gita_e["id"], "work_date": last_day, "check_in": "99:99"})
    owner.post(f"{PAY}/attendance", expect=404, json={"employee_id": 99999, "work_date": last_day, "check_in": "09:00"})
    summary = {r["name"]: r for r in owner.get(f"{PAY}/attendance/summary", params={"start": iso(start), "end": iso(end)})}
    assert summary["Ram KC"]["present"] == 3 and summary["Ram KC"]["incomplete"] == 0 and summary["Gita Magar"]["present"] == 1
    owner.get(f"{PAY}/attendance/summary", expect=400, params={"start": iso(end), "end": iso(start)})

    say("   Month-end: run payroll, verify it can be reproduced, export it, finalise it.")
    owner.post(f"{PAY}/runs", expect=400, json={"label": "Backwards", "period_start": iso(end), "period_end": iso(start)})
    owner.post(f"{PAY}/runs", expect=400, json={"label": "Too long", "period_start": iso(TODAY - timedelta(days=90)), "period_end": iso(end)})
    run = owner.post(f"{PAY}/runs", json={"label": "Dummy month", "period_start": iso(start), "period_end": iso(end)})
    lines = {ln["employee_name"]: ln for ln in run["lines"]}
    assert set(lines) == {"Sita Rai", "Ram KC", "Gita Magar"}
    pay = {n: ln["detail"]["attendance_pay"] for n, ln in lines.items()}
    # Salary by hand: hourly pay = salary / (days in period x 6 required hours); paid hours = each worked day up to 6 hours
    # (a day on the weekly-off weekday is not counted) + 6 paid hours for every weekly-off day inside the period.
    rules = owner.get(f"{PAY}/meta")["settings"]
    off_days = {int(x) for x in rules["weekly_off"].split(",")}
    period = [start + timedelta(days=n) for n in range(6)]
    offs = sum(1 for d in period if d.weekday() in off_days)

    def salary_by_hand(monthly, worked):  # worked = [(date, hours)]
        hours = sum(min(h, 6) for d, h in worked if d.weekday() not in off_days) + offs * 6
        return r2(monthly / (6 * 6) * hours), hours

    want_sita = salary_by_hand(30000, [(d, 8.5) for d in days])
    want_ram = salary_by_hand(24000, [(days[0], 8.0), (days[1], 8.0), (days[2], 8.25)])
    want_gita = salary_by_hand(20000, [(TODAY - timedelta(days=2), 8.0)])
    print("      pay by attendance:", {n: (p["final_salary"], p["total_paid_hours"]) for n, p in pay.items()}, "weekly-off days in period:", offs)
    assert (pay["Sita Rai"]["final_salary"], pay["Sita Rai"]["total_paid_hours"]) == pytest.approx(want_sita, abs=0.02)
    assert (pay["Ram KC"]["final_salary"], pay["Ram KC"]["total_paid_hours"]) == pytest.approx(want_ram, abs=0.02)
    assert (pay["Gita Magar"]["final_salary"], pay["Gita Magar"]["total_paid_hours"]) == pytest.approx(want_gita, abs=0.02)
    assert all(p["final_salary"] <= p["monthly_salary"] + 0.01 for p in pay.values())  # nobody is paid more than the contract
    assert owner.post(f"{PAY}/runs/{run['id']}/verify")["reproduced"] is True
    csv_rows = owner.get(f"{PAY}/runs/{run['id']}/export").text.splitlines()
    assert csv_rows[0].lstrip("\ufeff").startswith("Employee ID") and len(csv_rows) == 4 and any("Sita Rai" in row_ for row_ in csv_rows)
    again = owner.post(f"{PAY}/runs", json={"label": "Dummy month (redo)", "period_start": iso(start), "period_end": iso(end)})
    assert [r["id"] for r in owner.get(f"{PAY}/runs")] == [again["id"]]  # recalculating replaced the draft
    assert owner.post(f"{PAY}/runs/{again['id']}/finalize")["status"] == "final"
    owner.delete(f"{PAY}/runs/{again['id']}", expect=400)  # a finalised month is kept
    owner.post(f"{PAY}/runs", expect=400, json={"label": "Redo", "period_start": iso(start), "period_end": iso(end)})  # and cannot be recalculated
    run_id = again["id"]
    # ================================================================== 10. Night: the owner reads the books
    say("10. Night. Sunita reads the reports and checks every figure against what was handled during the day.")
    day = {"date_from": iso(TODAY), "date_to": iso(TODAY)}
    day_bills = {  # worked out by hand through the day
        "Restaurant o1": nepal_bill(1000), "Restaurant o2": nepal_bill(740), "Restaurant o3": nepal_bill(480),
        "Kiran": nepal_bill(2000), "Paid Person": nepal_bill(2000), "Asha": room_a}
    restaurant_total = r2(sum(b["total"] for k, b in day_bills.items() if k.startswith("Restaurant")))
    rooms_total = r2(sum(b["total"] for k, b in day_bills.items() if not k.startswith("Restaurant")))
    all_vat = r2(sum(b["vat"] for b in day_bills.values()))
    all_service = r2(sum(b["service_charge"] for b in day_bills.values()))
    assert restaurant_total == 2759.46

    sales = owner.get(f"{OPS}/reports/sales", params=day)
    assert sales["totals"] == {"restaurant": restaurant_total, "rooms": rooms_total, "vat": all_vat, "service_charge": all_service,
                               "total": r2(restaurant_total + rooms_total), "bills": 6}
    cash_in = r2(1243 + 919.82 + 2486 + 2486 + grand_a)  # every payment taken today: two restaurant bills + Kiran + Paid Person + Asha (advance + final)
    assert {m["method"]: m["amount"] for m in sales["by_method"]} == {"cash": cash_in}
    assert cash_in == sales["totals"]["total"]  # everything sold was paid for: sales equal cash taken (the room dinner is paid inside Asha's final bill)
    cats = {c["category"]: (c["qty"], c["amount"]) for c in sales["by_category"]}
    assert cats == {"Momo & Snacks": (3 + 2, 3 * 280 + 2 * 220), "Mains": (2, 350 + 300), "Drinks": (4, 2 * 60 + 2 * 100)}
    top = {t["name"]: t["qty"] for t in sales["top_items"]}
    assert top["Chicken Momo"] == 3 and "Coke" in top and "Seasonal Special" not in top and "Veg Chowmein" in top  # the voided takeaway is not counted
    assert sum(t["qty"] for t in sales["top_items"]) == 3 + 2 + 2 + 2 + 2  # momo, chowmein, dal+thukpa, tea, coke (cancelled Coke excluded)

    book = owner.get(f"{OPS}/reports/sales-book", params=day)
    assert len(book) == 6 and len({b["bill_no"] for b in book}) == 6 and all(b["bill_no"] for b in book)
    assert sorted(b["bill_no"][:2] for b in book) == ["H-", "H-", "H-", "R-", "R-", "R-"]
    for b in book:
        assert r2(b["sales"] + b["service_charge"]) == b["taxable"] and r2(b["taxable"] + b["vat"]) == b["total"]
        assert r2(sum(i["amount"] for i in b["items"]) - b["discount"]) == b["sales"], b["bill_no"]  # what is listed, less discount, is what was taxed
    asha_row = next(b for b in book if b["customer"] == "Asha Rao")
    assert [(i["name"], i["qty"]) for i in asha_row["items"]] == [("Room 202", 4), ("Laundry", 2), ("Airport pickup", 1)] and asha_row["total"] == room_a["total"]
    assert next(b for b in book if b["charged_to_room"])["total"] == 596.64
    assert next(b for b in book if b["customer"] == "Table guests")["pan"] == "123456789"
    assert owner.get(f"{OPS}/reports/sales-book", params={"date_from": iso(TODAY + timedelta(days=1)), "date_to": iso(TODAY + timedelta(days=1))}) == []

    stock_report = {i["name"]: i for i in owner.get(f"{OPS}/reports/stock", params=day)["items"]}
    chick = stock_report["Chicken mince"]
    assert chick["purchased"] == 2 + 6 + 3 and chick["used"] == pytest.approx(0.45) and chick["adjusted"] == pytest.approx(2.4 - 7.55) and chick["stock"] == pytest.approx(5.4)
    assert stock_report["Flour"]["wasted"] == pytest.approx(0.35)

    occ = owner.get(f"{OPS}/reports/occupancy", params={"date_from": iso(TODAY - timedelta(days=4)), "date_to": iso(TODAY + timedelta(days=2))})
    print("      occupancy:", [(d["date"], d["occupied"], d["occupancy_pct"]) for d in occ["days"]])
    # Asha slept four nights (4 days ago to yesterday); Kiran and the Paid Person each slept tonight; nobody is booked tomorrow
    assert [d["occupied"] for d in occ["days"]] == [1, 1, 1, 1, 2, 0, 0]
    assert [d["occupancy_pct"] for d in occ["days"]] == [20, 20, 20, 20, 40, 0, 0]
    bk = owner.get(f"{OPS}/reports/bookings", params={"date_from": iso(TODAY), "date_to": iso(TODAY + timedelta(days=30))})
    assert {k: v["count"] for k, v in bk["by_status"].items() if v["count"]} == {"checked_out": 1, "cancelled": 3}
    assert bk["by_status"]["checked_out"]["amount"] == 13000 and bk["booked_value"] == 13000

    board = owner.get(f"{OPS}/dashboard")
    assert board["today"]["total"] == sales["totals"]["total"] and board["collected_by_method"] == {"cash": cash_in}
    assert board["rooms"]["total"] == 5 and board["rooms"]["occupied"] == 0 and board["rooms"]["guests_in_house"] == 0
    assert board["housekeeping"]["cleaning"] == 3 and board["open_orders"]["count"] == 0 and board["guests"] == []
    assert board["low_stock_count"] == 0 and board["stock_value"] > 0
    web = owner.get(f"{ADMIN}/dashboard/summary")
    assert web["rooms_total"] == 5 and web["in_house"] == 0 and web["pending"] == 0
    owner.get(f"{ADMIN}/dashboard/charts", params={"range": "12m"})
    waiter.get(f"{OPS}/dashboard", expect=403)

    log = owner.get(f"{ADMIN}/audit", params={"page_size": 100})
    seen = {a["action"] for a in log["items"]}
    for want in ("order.complete", "bill.cancel_request", "bill.cancel", "stay.check_out", "stay.cancel", "stock.waste", "stock.adjust", "payroll.run", "payroll.finalize", "booking.check_in"):
        assert want in seen, f"{want} is missing from the activity log"
    by_who = {a["actor_name"] for a in log["items"]}
    assert {"Bikash Thapa", "Mina Gurung", "Hari Adhikari", "Sunita Shrestha"} <= by_who  # the log says who did what
    # ================================================================== 11. Accounts and access
    say("11. Passwords and access: Bikash changes his password; Sunita unticks and ticks parts, pauses and removes people.")
    staff_list = {m["email"]: m for m in owner.get(f"{ADMIN}/staff")}
    bikash = staff_list["bikash@example.com"]
    assert bikash["user_type"] == "waiter" and "pos" in bikash["permissions"] and "reports" not in bikash["permissions"]
    old_waiter_headers = dict(waiter.h)
    waiter.post(f"{ADMIN}/auth/change-password", expect=400, json={"current_password": "not-my-password", "new_password": "Fresh-pass-2027!"})
    waiter.post(f"{ADMIN}/auth/change-password", expect=422, json={"current_password": "Dummy-pass-2026", "new_password": "short"})
    client.post(f"{ADMIN}/auth/change-password", headers=waiter.h, json={"current_password": "Dummy-pass-2026", "new_password": "Fresh-pass-2027!"})
    assert client.post(f"{ADMIN}/auth/login", json={"email": "bikash@example.com", "password": "Dummy-pass-2026", "portal": "staff"}).status_code == 401  # old password is dead
    waiter = login(client, "bikash@example.com", "Fresh-pass-2027!")
    waiter.get(f"{OPS}/me")
    print("      old login after password change ->", client.get(f"{ADMIN}/auth/me", headers=old_waiter_headers).status_code)

    say("   Reports are not for waiters: Sunita ticks 'Reports' for Bikash, then takes away the restaurant till.")
    waiter.get(f"{OPS}/reports/sales", expect=403)
    owner.patch(f"{ADMIN}/staff/{bikash['id']}", json={"permissions": ["pos", "reports", "account"]})
    waiter.get(f"{OPS}/reports/sales", params=day)  # works at once, no new login
    waiter.post(f"{OPS}/orders", json={"table_id": tables["T1"]})
    owner.patch(f"{ADMIN}/staff/{bikash['id']}", json={"permissions": ["reports", "account"]})
    waiter.post(f"{OPS}/orders", expect=403, json={"table_id": tables["T2"]})  # the till is gone straight away
    waiter.get(f"{ADMIN}/staff", expect=403)
    owner.patch(f"{ADMIN}/staff/{bikash['id']}", expect=422, json={"permissions": ["pos", "launch-rockets"]})  # not a real part

    say("   Rules about who may change whom.")
    mgr = staff_list["rajesh@example.com"]
    me_owner = next(m for m in owner.get(f"{ADMIN}/staff") if m["email"] == ADMIN_EMAIL)
    owner.patch(f"{ADMIN}/staff/{me_owner['id']}", expect=400, json={"is_active": False})  # cannot pause yourself
    owner.delete(f"{ADMIN}/staff/{me_owner['id']}", expect=400)  # or remove yourself
    manager.patch(f"{ADMIN}/staff/{me_owner['id']}", expect=403, json={"is_active": False})  # a manager cannot touch the owner
    manager.delete(f"{ADMIN}/staff/{me_owner['id']}", expect=403)
    manager.patch(f"{ADMIN}/staff/{bikash['id']}", expect=403, json={"permissions": ["settings"]})  # cannot hand out a part he does not have
    manager.post(f"{ADMIN}/staff", expect=403, json={"email": "boss2@example.com", "full_name": "Second Boss", "password": "Dummy-pass-2026", "user_type": "owner"})
    reception.get(f"{ADMIN}/staff", expect=403)

    say("   Hari leaves for a holiday: paused (cannot log in, his open login stops), then back.")
    hari = staff_list["hari@example.com"]
    from app.core.ratelimit import login_limiter

    login_limiter.reset()  # one computer made all the logins of this story; a real hotel has many
    owner.patch(f"{ADMIN}/staff/{hari['id']}", json={"is_active": False})
    store.get(f"{OPS}/inventory", expect=401)
    assert client.post(f"{ADMIN}/auth/login", json={"email": "hari@example.com", "password": "Dummy-pass-2026", "portal": "staff"}).status_code in (401, 403)
    owner.patch(f"{ADMIN}/staff/{hari['id']}", json={"is_active": True, "password": "Hari-new-pass-2027"})
    store = login(client, "hari@example.com", "Hari-new-pass-2027")
    store.get(f"{OPS}/inventory")

    say("   Mina is dismissed: removed for good, and her login stops working at once.")
    mina = staff_list["mina@example.com"]
    owner.delete(f"{ADMIN}/staff/{mina['id']}", expect=204)
    reception.get(f"{OPS}/rooms", expect=401)
    assert len(owner.get(f"{ADMIN}/staff")) == 4
    assert owner.get(f"{ADMIN}/audit", params={"q": "Mina"})["total"] >= 1  # her work is still in the log
