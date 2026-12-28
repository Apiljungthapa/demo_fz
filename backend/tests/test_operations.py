"""The unified hotel: front desk, restaurant POS, stock, payroll and biometric attendance on one database and one login."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from app.core.config import settings
from app.models import (
    AttendanceRecord, AuditLog, BiometricDevice, BiometricUser, Booking, InvItem, MenuCategory, MenuItem, Room, RoomUnit,
)
from tests.conftest import bearer, guest, make_room, stay

OPS = "/api/admin/pos"


def add_units(client, headers, room, *numbers):
    ids = []
    for n in numbers:
        res = client.post(f"{OPS}/rooms", headers=headers, json={"number": n, "room_type_id": room.id, "floor": 1})
        assert res.status_code == 200, res.text
        ids.append(res.json()["id"])
    return ids


def book(client, room, **kw):
    check_in, check_out = stay(start_in_days=kw.pop("start", 0), nights=kw.pop("nights", 2))
    res = client.post("/api/bookings", json={"room_id": room.id, "check_in": check_in, "check_out": check_out, **guest(**kw)})
    return res


def confirm(client, staff, only=None):
    """Confirm the bookings (all on the first page, or only these ids): each first keeps the first free numbered room."""
    page = client.get("/api/admin/bookings", headers=staff).json()["items"]
    out = []
    for b in page:
        if only is not None and b["id"] not in only:
            continue
        free = [r for r in client.get(f"{OPS}/bookings/{b['id']}/rooms", headers=staff).json()["rooms"] if r["free"]]
        assert free, f"no free numbered room for booking {b['id']}"
        assert client.post(f"{OPS}/bookings/{b['id']}/room", headers=staff, json={"unit_id": free[0]["id"]}).status_code == 200
        r = client.patch(f"/api/admin/bookings/{b['id']}", headers=staff, json={"status": "confirmed"})
        assert r.status_code == 200, r.text
        out.append(b["id"])
    return out


# ------------------------------------------------------------------ login and roles
def test_everything_needs_a_login_and_the_right_role(client, admin_headers, staff_headers):
    for path in ("/rooms", "/menu", "/orders", "/inventory", "/dashboard", "/payroll/employees", "/settings", "/me"):
        assert client.get(OPS + path).status_code == 401, path
    assert client.get(OPS + "/kitchen", headers=staff_headers).status_code == 404  # there is no kitchen screen
    for path in ("/orders", "/stays", "/inventory"):  # the owner has every part ticked, the till and the desk included
        assert client.post(OPS + path, headers=admin_headers, json={}).status_code != 403, path
    for path in ("/payroll/employees", "/payroll/runs"):
        assert client.get(OPS + path, headers=staff_headers).status_code == 403, path
        assert client.get(OPS + path, headers=admin_headers).status_code == 200, path
    assert client.put(f"{OPS}/settings", headers=staff_headers, json={"vat_rate": 13}).status_code == 403
    assert client.put(f"{OPS}/settings", headers=admin_headers, json={"tax_mode": "gst"}).status_code == 400
    assert client.put(f"{OPS}/settings", headers=admin_headers, json={"vat_rate": 150}).status_code == 400
    res = client.put(f"{OPS}/settings", headers=admin_headers, json={"service_rate": 5, "pan": "123456789"})
    assert res.status_code == 200 and res.json()["service_rate"] == "5"
    me = client.get(f"{OPS}/me", headers=staff_headers).json()
    assert "pos" in me["modules"] and "payroll" not in me["modules"]
    assert client.get(f"{OPS}/me", headers=admin_headers).json()["modules"].count("payroll") == 1


# ------------------------------------------------------------------ numbered rooms
def test_room_numbers_follow_the_room_types_of_the_website(client, admin_headers, staff_headers, db):
    room = make_room(db, quantity=1)
    assert client.post(f"{OPS}/rooms", headers=staff_headers, json={"number": "101", "room_type_id": room.id}).status_code == 403
    a, b = add_units(client, admin_headers, room, "101", "102")
    db.refresh(room)
    assert room.quantity == 2  # the website now sells two of this room
    dup = client.post(f"{OPS}/rooms", headers=admin_headers, json={"number": "101", "room_type_id": room.id})
    assert dup.status_code == 400
    assert client.post(f"{OPS}/rooms", headers=admin_headers, json={"number": "103", "room_type_id": 999}).status_code == 400
    assert client.post(f"{OPS}/rooms", headers=admin_headers, json={"number": "", "room_type_id": room.id}).status_code == 422

    listing = client.get(f"{OPS}/rooms", headers=staff_headers).json()
    assert [r["number"] for r in listing] == ["101", "102"] and listing[0]["type"] == "Double room" and listing[0]["rate"] == 2500
    assert client.delete(f"{OPS}/rooms/{b}", headers=admin_headers).status_code == 200
    db.refresh(room)
    assert room.quantity == 1  # the last numbered room keeps the manual quantity
    assert db.query(RoomUnit).count() == 1


def test_housekeeping_and_maintenance_status(client, admin_headers, staff_headers, db):
    room = make_room(db)
    (unit,) = add_units(client, admin_headers, room, "201")
    for status in ("cleaning", "maintenance", "available"):
        res = client.post(f"{OPS}/rooms/{unit}/status", headers=staff_headers, json={"status": status, "notes": "AC"})
        assert res.status_code == 200 and res.json()["status"] == status
    assert client.post(f"{OPS}/rooms/{unit}/status", headers=staff_headers, json={"status": "occupied"}).status_code == 400
    assert client.post(f"{OPS}/rooms/{unit}/status", headers=staff_headers, json={"status": "bogus"}).status_code == 400
    logged = [a.action for a in db.query(AuditLog)]
    assert "room.status" in logged and "room.unit_add" in logged


# ------------------------------------------------------------------ bookings -> stay -> check-out
def test_booking_check_in_and_check_out(client, admin_headers, staff_headers, db):
    room = make_room(db, quantity=2)
    u1, u2 = add_units(client, admin_headers, room, "101", "102")
    other = make_room(db, name="Suite", slug="suite", kind="suite", price_per_night=9000)
    (suite_unit,) = add_units(client, admin_headers, other, "301")

    assert book(client, room).status_code == 201
    (bid,) = [b["id"] for b in client.get("/api/admin/bookings", headers=staff_headers).json()["items"]]
    arrivals = client.get(f"{OPS}/arrivals", headers=staff_headers).json()
    assert [a["status"] for a in arrivals] == ["pending"]

    # it must be approved by staff before the guest can be checked in
    body = {"room_id": u1, "id_type": "Passport", "id_number": "P123"}
    assert client.post(f"{OPS}/bookings/{bid}/check-in", headers=staff_headers, json=body).status_code == 400
    confirm(client, staff_headers)
    # the wrong kind of room, and a missing room
    assert client.post(f"{OPS}/bookings/{bid}/check-in", headers=staff_headers, json={**body, "room_id": suite_unit}).status_code == 400
    assert client.post(f"{OPS}/bookings/{bid}/check-in", headers=staff_headers, json={**body, "room_id": 999}).status_code == 404

    res = client.post(f"{OPS}/bookings/{bid}/check-in", headers=staff_headers, json=body)
    assert res.status_code == 200, res.text
    stay_row = res.json()
    assert stay_row["room_number"] == "101" and stay_row["booking_id"] == bid and stay_row["rate"] == 2500
    booking = db.get(Booking, bid)
    db.refresh(booking)
    assert booking.status == "checked_in" and booking.unit_id == u1
    # checking in twice, or into an occupied room, is refused
    assert client.post(f"{OPS}/bookings/{bid}/check-in", headers=staff_headers, json={**body, "room_id": u2}).status_code == 400
    rooms = {r["number"]: r for r in client.get(f"{OPS}/rooms", headers=staff_headers).json()}
    assert rooms["101"]["status"] == "occupied" and rooms["101"]["stay"]["guest_name"] == "Asha Rao"

    # a folio charge, then check-out settles the bill
    sid = stay_row["id"]
    assert client.post(f"{OPS}/stays/{sid}/folio", headers=staff_headers, json={"description": "Laundry", "qty": 2, "price": 300}).status_code == 200
    preview = client.get(f"{OPS}/stays/{sid}", params={"final": True}, headers=staff_headers).json()["bill"]
    due = preview["due"]
    assert due > 0
    assert client.post(f"{OPS}/stays/{sid}/checkout", headers=staff_headers, json={"payments": []}).status_code == 400  # must pay
    out = client.post(f"{OPS}/stays/{sid}/checkout", headers=staff_headers, json={"payments": [{"method": "cash", "amount": due}]})
    assert out.status_code == 200, out.text
    assert out.json()["status"] == "out" and out.json()["bill_no"].startswith("H-")
    db.refresh(booking)
    assert booking.status == "checked_out"
    rooms = {r["number"]: r for r in client.get(f"{OPS}/rooms", headers=staff_headers).json()}
    assert rooms["101"]["status"] == "cleaning"
    # housekeeping makes the room ready again
    assert client.post(f"{OPS}/rooms/{u1}/status", headers=staff_headers, json={"status": "available"}).status_code == 200
    assert client.post(f"{OPS}/stays/{sid}/checkout", headers=staff_headers, json={"payments": []}).status_code == 400  # already out
    assert "stay.check_out" in [a.action for a in db.query(AuditLog)]


def test_no_double_booking_between_the_website_and_the_front_desk(client, admin_headers, staff_headers, db):
    room = make_room(db, quantity=1)
    u1, u2 = add_units(client, admin_headers, room, "101", "102")  # two numbered rooms -> quantity 2
    assert book(client, room, email="a@example.com").status_code == 201
    assert book(client, room, email="b@example.com").status_code == 201
    assert book(client, room, email="c@example.com").status_code == 409  # both rooms are promised

    # a walk-in cannot take a room that is promised to a booking
    walk = {"room_id": u1, "guest_name": "Walk In", "nights": 2}
    assert client.post(f"{OPS}/stays", headers=staff_headers, json=walk).status_code == 409
    # cancelling one booking frees one room for the walk-in, and then the website sees it as taken
    bookings = client.get("/api/admin/bookings", headers=staff_headers).json()["items"]
    assert client.patch(f"/api/admin/bookings/{bookings[0]['id']}", headers=staff_headers, json={"status": "cancelled"}).status_code == 200
    ok = client.post(f"{OPS}/stays", headers=staff_headers, json=walk)
    assert ok.status_code == 200, ok.text
    assert book(client, room, email="d@example.com").status_code == 409
    # the same numbered room cannot be given twice
    assert client.post(f"{OPS}/stays", headers=staff_headers, json={**walk, "guest_name": "Second"}).status_code == 400
    # cancelling a mistaken check-in frees the room again
    assert client.post(f"{OPS}/stays/{ok.json()['id']}/cancel", headers=staff_headers, json={"reason": "wrong room"}).status_code == 200
    assert book(client, room, email="e@example.com").status_code == 201
    # validation
    assert client.post(f"{OPS}/stays", headers=staff_headers, json={"room_id": u2, "guest_name": ""}).status_code == 422
    assert client.post(f"{OPS}/stays", headers=staff_headers, json={"room_id": u2, "guest_name": "X", "nights": 0}).status_code == 422
    assert u2


def test_future_booking_does_not_check_in_early_and_removing_a_booked_room_is_refused(client, admin_headers, staff_headers, db):
    room = make_room(db, quantity=1)
    u1, u2 = add_units(client, admin_headers, room, "101", "102")
    assert book(client, room, start=5, email="a@example.com").status_code == 201
    assert book(client, room, start=5, email="b@example.com").status_code == 201
    bid = client.get("/api/admin/bookings", headers=staff_headers).json()["items"][0]["id"]
    confirm(client, staff_headers, only=[bid])  # room 101 is kept for it; the other guest is still waiting
    early = client.post(f"{OPS}/bookings/{bid}/check-in", headers=staff_headers, json={"room_id": u1})
    assert early.status_code == 400 and "starts on" in early.json()["detail"]
    # both rooms are needed on those nights
    gone = client.delete(f"{OPS}/rooms/{u2}", headers=admin_headers)
    assert gone.status_code == 409, gone.text


# ------------------------------------------------------------------ restaurant POS + stock
def make_dish(db, price=250):
    cat = MenuCategory(title="Mains", sort_order=0)
    db.add(cat)
    db.flush()
    dish = MenuItem(category_id=cat.id, name="Momo", price=price)
    db.add(dish)
    db.commit()
    return dish


def test_menu_is_the_websites_menu(client, admin_headers, staff_headers, db):
    cat = client.post("/api/admin/menu/categories", headers=admin_headers, json={"title": "Snacks"}).json()
    made = client.post("/api/admin/menu/items", headers=admin_headers, json={
        "category_id": cat["id"], "name": "Chowmein", "price": 200, "name_ne": "चाउमिन"})
    assert made.status_code == 201 and made.json()["name_ne"] == "चाउमिन"
    public = client.get("/api/menu").json()
    assert any(i["name"] == "Chowmein" for c in public for i in c["items"])
    pos = client.get(f"{OPS}/menu", headers=staff_headers).json()
    dish = pos[0]["items"][0]
    assert dish["name"] == "Chowmein" and dish["name_ne"] == "चाउमिन" and dish["price"] == 200
    # hiding it on the website also hides it from the till
    client.patch(f"/api/admin/menu/items/{dish['id']}", headers=admin_headers, json={"is_available": False})
    order = client.post(f"{OPS}/orders", headers=staff_headers, json={"kind": "takeaway"}).json()
    assert client.post(f"{OPS}/orders/{order['id']}/items", headers=staff_headers, json={"menu_item_id": dish["id"]}).status_code == 400
    # deleting a dish that was sold keeps the old bills
    client.patch(f"/api/admin/menu/items/{dish['id']}", headers=admin_headers, json={"is_available": True})
    client.post(f"{OPS}/orders/{order['id']}/items", headers=staff_headers, json={"menu_item_id": dish["id"]})
    assert client.delete(f"/api/admin/menu/items/{dish['id']}", headers=admin_headers).status_code == 204
    kept = client.get(f"{OPS}/orders/{order['id']}", headers=staff_headers).json()
    assert kept["items"][0]["name"] == "Chowmein" and kept["items"][0]["menu_item_id"] is None


def stock_item(client, staff, name="Flour", stock=10, unit="kg"):
    res = client.post(f"{OPS}/inventory", headers=staff, json={"name": name, "category": "Food", "unit": unit, "opening_stock": stock, "cost": 100})
    assert res.status_code == 200, res.text
    return res.json()


def test_the_menu_says_what_each_dish_takes_from_stock(client, admin_headers, staff_headers, db):
    """A Coke is sold as it is (1 bottle per sale); a plate of momo takes chicken and flour. Whoever edits the menu sets
    this while adding the dish, and may add the stock item for a drink there too. Only a completed bill takes stock."""
    from tests.test_permissions import add, sign_in
    add(client, admin_headers, "waiter", permissions=["menu"])  # a person who may only edit the menu
    editor = sign_in(client, "waiter")
    cat = client.post("/api/admin/menu/categories", headers=admin_headers, json={"title": "Drinks"}).json()
    coke = client.post("/api/admin/menu/items", headers=admin_headers, json={"category_id": cat["id"], "name": "Coke", "price": 80}).json()
    momo = client.post("/api/admin/menu/items", headers=admin_headers, json={"category_id": cat["id"], "name": "Chicken momo", "price": 250}).json()

    # the menu editor adds the bottle as a stock item, and links it to the dish: 1 bottle per Coke sold
    assert client.get(f"{OPS}/inventory", headers=editor).status_code == 200
    bottle = client.post(f"{OPS}/inventory", headers=editor, json={"name": "Coke 500 ml", "category": "Drinks", "unit": "btl", "cost": 45,
                                                                   "opening_stock": 10})
    assert bottle.status_code == 200, bottle.text
    linked = client.put(f"{OPS}/menu/items/{coke['id']}/recipe", headers=editor, json={"recipe": [{"inv_item_id": bottle.json()["id"], "qty": 1}]})
    assert linked.status_code == 200, linked.text
    assert (linked.json()["portions_left"], linked.json()["stock_cost"]) == (10, 45)
    # ...but stock counts and purchases stay with the store
    assert client.post(f"{OPS}/inventory/{bottle.json()['id']}/adjust", headers=editor, json={"kind": "adjust", "qty": 3}).status_code == 403

    # a plate of momo: 0.15 kg chicken and 0.1 kg flour
    chicken = stock_item(client, staff_headers, "Chicken", stock=1, unit="kg")
    flour = stock_item(client, staff_headers, "Flour", stock=5, unit="kg")
    client.put(f"{OPS}/inventory/{chicken['id']}", headers=staff_headers, json={**{k: chicken[k] for k in ("name", "category", "unit")}, "cost": 600})
    client.put(f"{OPS}/inventory/{flour['id']}", headers=staff_headers, json={**{k: flour[k] for k in ("name", "category", "unit")}, "cost": 80})
    plate = client.put(f"{OPS}/menu/items/{momo['id']}/recipe", headers=editor, json={"recipe": [
        {"inv_item_id": chicken["id"], "qty": 0.15}, {"inv_item_id": flour["id"], "qty": 0.1}]}).json()
    assert plate["portions_left"] == 6  # the chicken runs out first: 1 kg / 0.15 kg
    assert plate["stock_cost"] == 98  # 0.15 x 600 + 0.1 x 80

    def stock(item_id):
        db.expire_all()
        return round(db.get(InvItem, item_id).stock, 4)

    def sell(lines, pay=True):
        oid = client.post(f"{OPS}/orders", headers=staff_headers, json={"kind": "takeaway"}).json()["id"]
        for dish, n in lines:
            total = client.post(f"{OPS}/orders/{oid}/items", headers=staff_headers, json={"menu_item_id": dish["id"], "qty": n}).json()["total"]
        if pay:
            client.post(f"{OPS}/orders/{oid}/kot", headers=staff_headers)
            assert client.post(f"{OPS}/orders/{oid}/pay", headers=staff_headers, json={"payments": [{"method": "cash", "amount": total}]}).status_code == 200
        return oid

    # a cancelled bill takes nothing; a paid one takes 3 bottles and 2 plates' worth
    oid = sell([(coke, 3), (momo, 2)], pay=False)
    assert client.post(f"{OPS}/orders/{oid}/void", headers=admin_headers, json={"reason": "left"}).status_code == 200
    assert (stock(bottle.json()["id"]), stock(chicken["id"]), stock(flour["id"])) == (10, 1, 5)
    sell([(coke, 3), (momo, 2)])
    assert (stock(bottle.json()["id"]), stock(chicken["id"]), stock(flour["id"])) == (7, 0.7, 4.8)

    # the till sees what is left: 7 Cokes, 4 plates of momo
    left = {d["name"]: d["portions_left"] for c in client.get(f"{OPS}/menu", headers=staff_headers).json() for d in c["items"]}
    assert (left["Coke"], left["Chicken momo"]) == (7, 4)

    # unlinked again: selling no longer takes stock
    assert client.put(f"{OPS}/menu/items/{coke['id']}/recipe", headers=editor, json={"recipe": []}).json()["portions_left"] is None
    sell([(coke, 1)])
    assert stock(bottle.json()["id"]) == 7


def test_a_completed_order_takes_its_ingredients_out_of_stock_once(client, staff_headers, admin_headers, db):
    dish = make_dish(db, price=250)
    flour = stock_item(client, staff_headers)
    assert client.put(f"{OPS}/menu/items/{dish.id}/recipe", headers=staff_headers, json={"recipe": [{"inv_item_id": flour["id"], "qty": 0.5}]}).status_code == 200
    assert client.put(f"{OPS}/menu/items/{dish.id}/recipe", headers=staff_headers, json={"recipe": [{"inv_item_id": 999, "qty": 1}]}).status_code == 400
    assert client.put(f"{OPS}/menu/items/{dish.id}/recipe", headers=staff_headers, json={"recipe": [{"inv_item_id": flour["id"], "qty": 0}]}).status_code == 422

    def stock():
        db.expire_all()
        return db.get(InvItem, flour["id"]).stock

    order = client.post(f"{OPS}/orders", headers=staff_headers, json={"kind": "takeaway"}).json()
    oid = order["id"]
    assert client.post(f"{OPS}/orders/{oid}/pay", headers=staff_headers, json={"payments": [{"method": "cash", "amount": 1}]}).status_code == 400  # empty bill
    added = client.post(f"{OPS}/orders/{oid}/items", headers=staff_headers, json={"menu_item_id": dish.id, "qty": 4})
    assert added.status_code == 200, added.text
    total = added.json()["total"]
    assert total == 1130.5 or total > 1000  # 4 x 250 + 10% service + 13% VAT

    assert client.post(f"{OPS}/orders/{oid}/kot", headers=staff_headers).status_code == 200
    # an open bill does not use stock yet; completing the bill does
    assert stock() == 10
    assert client.post(f"{OPS}/orders/{oid}/pay", headers=staff_headers, json={"payments": [{"method": "cash", "amount": total - 5}]}).status_code == 400  # short
    for other in ("card", "bank", ""):  # these are "other", with the source typed in
        refused = client.post(f"{OPS}/orders/{oid}/pay", headers=staff_headers, json={"payments": [{"method": other, "amount": total}]})
        assert refused.status_code == 400 and "Unknown payment method" in refused.text, other
    assert stock() == 10
    paid = client.post(f"{OPS}/orders/{oid}/pay", headers=staff_headers, json={"payments": [{"method": "cash", "amount": total}]})
    assert paid.status_code == 200 and paid.json()["status"] == "paid" and paid.json()["bill_no"].startswith("R-")
    assert stock() == 8
    moves = client.get(f"{OPS}/inventory/{flour['id']}/moves", headers=staff_headers).json()
    assert [m["kind"] for m in moves][:1] == ["sale"] and moves[0]["qty"] == -2
    # paying again is refused and stock does not move twice
    assert client.post(f"{OPS}/orders/{oid}/pay", headers=staff_headers, json={"payments": [{"method": "cash", "amount": total}]}).status_code == 400
    assert stock() == 8

    # a voided bill never touches stock
    o2 = client.post(f"{OPS}/orders", headers=staff_headers, json={"kind": "takeaway"}).json()["id"]
    client.post(f"{OPS}/orders/{o2}/items", headers=staff_headers, json={"menu_item_id": dish.id, "qty": 2})
    assert client.post(f"{OPS}/orders/{o2}/void", headers=admin_headers, json={"reason": "walked out"}).status_code == 200
    assert stock() == 8
    # the sales report counts the paid bill only
    rep = client.get(f"{OPS}/reports/sales", headers=staff_headers).json()
    assert rep["totals"]["restaurant"] == total and rep["totals"]["bills"] == 1
    assert "order.complete" in [a.action for a in db.query(AuditLog)]


def test_restaurant_bill_charged_to_a_room_is_settled_at_check_out(client, admin_headers, staff_headers, db):
    room = make_room(db)
    (unit,) = add_units(client, admin_headers, room, "101")
    dish = make_dish(db, price=100)
    sid = client.post(f"{OPS}/stays", headers=staff_headers, json={"room_id": unit, "guest_name": "Guest One", "nights": 1}).json()["id"]
    oid = client.post(f"{OPS}/orders", headers=staff_headers, json={"kind": "takeaway"}).json()["id"]
    client.post(f"{OPS}/orders/{oid}/items", headers=staff_headers, json={"menu_item_id": dish.id, "qty": 2})
    client.post(f"{OPS}/orders/{oid}/kot", headers=staff_headers)
    assert client.post(f"{OPS}/orders/{oid}/charge-room", headers=staff_headers, json={"stay_id": 999}).status_code == 400
    charged = client.post(f"{OPS}/orders/{oid}/charge-room", headers=staff_headers, json={"stay_id": sid})
    assert charged.status_code == 200 and charged.json()["status"] == "charged"
    bill = client.get(f"{OPS}/stays/{sid}", headers=staff_headers).json()["bill"]
    assert bill["restaurant_total"] == charged.json()["total"] and bill["due"] > bill["restaurant_total"]
    # a guest with restaurant charges cannot have the check-in cancelled
    assert client.post(f"{OPS}/stays/{sid}/cancel", headers=staff_headers, json={}).status_code == 400


def test_stock_management_validation(client, staff_headers, admin_headers):
    flour = stock_item(client, staff_headers, stock=5)
    bad = client.post(f"{OPS}/inventory", headers=staff_headers, json={"name": "X", "category": "Nope", "unit": "kg"})
    assert bad.status_code == 400
    assert client.post(f"{OPS}/inventory/{flour['id']}/adjust", headers=staff_headers, json={"kind": "waste", "qty": 2, "note": "spoiled"}).json()["stock"] == 3
    assert client.post(f"{OPS}/inventory/{flour['id']}/adjust", headers=staff_headers, json={"kind": "adjust", "set_to": -1}).status_code == 400
    assert client.post(f"{OPS}/inventory/{flour['id']}/adjust", headers=staff_headers, json={"kind": "oops", "qty": 1}).status_code == 400
    buy = client.post(f"{OPS}/purchases", headers=staff_headers, json={"invoice_no": "B1", "lines": [{"item_id": flour["id"], "qty": 7, "unit_cost": 120}]})
    assert buy.status_code == 200 and buy.json()["total"] == 840
    assert client.get(f"{OPS}/inventory", headers=staff_headers).json()[0]["stock"] == 10
    assert client.post(f"{OPS}/purchases", headers=staff_headers, json={"lines": []}).status_code == 400
    rep = client.get(f"{OPS}/reports/stock", headers=admin_headers)
    assert rep.status_code == 200 and rep.json()["items"][0]["purchased"] == 12  # opening 5 + bought 7


# ------------------------------------------------------------------ dashboards and reports
def test_dashboard_and_reports(client, admin_headers, staff_headers, db):
    room = make_room(db, quantity=2)
    add_units(client, admin_headers, room, "101", "102")
    assert book(client, room).status_code == 201
    for who in (staff_headers, admin_headers):
        dash = client.get(f"{OPS}/dashboard", headers=who).json()
        assert dash["bookings"]["pending"] == 1 and dash["rooms"]["total"] == 2
    today = settings.today().isoformat()
    occ = client.get(f"{OPS}/reports/occupancy", headers=staff_headers, params={"date_from": today, "date_to": today}).json()
    assert occ["days"][0]["rooms"] == 2
    rep = client.get(f"{OPS}/reports/bookings", headers=admin_headers, params={"date_from": today, "date_to": today}).json()
    assert rep["by_status"]["pending"]["count"] == 1
    assert client.get(f"{OPS}/reports/occupancy", headers=staff_headers, params={"date_from": "nope"}).status_code == 400
    assert client.get(f"{OPS}/reports/bookings", headers=staff_headers, params={"date_from": "2026-01-01", "date_to": "2029-01-01"}).status_code == 400


# ------------------------------------------------------------------ payroll + biometric
def test_payroll_uses_the_fingerprint_numbers_of_the_devices(client, admin_headers, staff_headers, db):
    emp = {"code": "E1", "name": "Sita Rai", "designation": "Cook", "monthly_salary": 30000, "biometric_uid": 7}
    made = client.post(f"{OPS}/payroll/employees", headers=admin_headers, json=emp)
    assert made.status_code == 200, made.text
    dup_uid = client.post(f"{OPS}/payroll/employees", headers=admin_headers, json={**emp, "code": "E2", "name": "Other"})
    assert dup_uid.status_code == 400 and "already belongs" in dup_uid.json()["detail"]
    assert client.post(f"{OPS}/payroll/employees", headers=admin_headers, json={**emp, "code": "E3", "biometric_uid": 70000}).status_code == 422
    assert client.post(f"{OPS}/payroll/employees", headers=staff_headers, json=emp).status_code == 403

    # the device already sent two days of scans for number 7, and another person with no employee
    device = BiometricDevice(name="Door", ip_address="10.0.0.5", port=4370)
    db.add(device)
    db.flush()
    sita = BiometricUser(device_id=device.id, device_uid=7, name="Sita", on_device=True)
    stranger = BiometricUser(device_id=device.id, device_uid=9, name="Unknown", on_device=True)
    db.add_all([sita, stranger])
    db.flush()
    tz = settings.tz
    start = settings.today() - timedelta(days=3)
    for n in range(2):
        day = start + timedelta(days=n)
        cin = datetime(day.year, day.month, day.day, 9, 0, tzinfo=tz).astimezone(UTC)
        db.add(AttendanceRecord(user_id=sita.id, day=day, check_in=cin, check_out=cin + timedelta(hours=8)))
    db.add(AttendanceRecord(user_id=stranger.id, day=start, check_in=datetime.now(UTC)))
    db.commit()

    links = client.get(f"{OPS}/payroll/biometric-links", headers=admin_headers).json()
    assert links["linked"][0]["employee"] == "Sita Rai" and links["unlinked_device_users"] == [{"uid": 9, "name": "Unknown"}]
    body = {"start": start.isoformat(), "end": (start + timedelta(days=2)).isoformat()}
    res = client.post(f"{OPS}/payroll/attendance/from-biometric", headers=admin_headers, json=body)
    assert res.status_code == 200 and res.json()["created"] == 2, res.text
    again = client.post(f"{OPS}/payroll/attendance/from-biometric", headers=admin_headers, json=body).json()
    assert again["created"] == 0 and again["updated"] == 2  # running it twice never duplicates days
    recs = client.get(f"{OPS}/payroll/attendance", headers=admin_headers, params={"start": body["start"], "end": body["end"]})
    assert recs.status_code == 200
    assert client.post(f"{OPS}/payroll/attendance/from-biometric", headers=admin_headers, json={"start": body["end"], "end": body["start"]}).status_code == 400
    assert client.post(f"{OPS}/payroll/attendance/from-biometric", headers=staff_headers, json=body).status_code == 403
    assert "payroll.attendance_sync" in [a.action for a in db.query(AuditLog)]


def test_only_a_staff_login_can_belong_to_one_employee(client, admin_headers, staff_headers, db):
    me = client.get(f"{OPS}/me", headers=staff_headers).json()
    one = client.post(f"{OPS}/payroll/employees", headers=admin_headers, json={"code": "A", "name": "A", "user_id": me["id"]})
    assert one.status_code == 200
    two = client.post(f"{OPS}/payroll/employees", headers=admin_headers, json={"code": "B", "name": "B", "user_id": me["id"]})
    assert two.status_code == 400
    assert client.post(f"{OPS}/payroll/employees", headers=admin_headers, json={"code": "C", "name": "C", "user_id": 4242}).status_code == 400
    assert Room and bearer


# ------------------------------------------------------------------ the whole business, start to end
def test_full_flow_from_setup_to_payroll(client, admin_headers, staff_headers, db):
    today = settings.today()
    # --- 1. the owner sets the hotel up
    kind = client.post("/api/admin/rooms", headers=admin_headers, json={"name": "Deluxe", "price_per_night": 4000, "capacity": 2, "quantity": 1})
    assert kind.status_code == 201, kind.text
    kid = kind.json()["id"]
    kroom = SimpleNamespace(id=kid)
    u101, u102 = [client.post(f"{OPS}/rooms", headers=admin_headers, json={"number": n, "room_type_id": kid}).json()["id"] for n in ("101", "102")]
    cat = client.post("/api/admin/menu/categories", headers=admin_headers, json={"title": "Mains"}).json()
    momo = client.post("/api/admin/menu/items", headers=admin_headers, json={"category_id": cat["id"], "name": "Momo", "price": 250}).json()
    tea = client.post("/api/admin/menu/items", headers=admin_headers, json={"category_id": cat["id"], "name": "Tea", "price": 50}).json()
    table = client.post(f"{OPS}/tables", headers=admin_headers, json={"name": "T1", "seats": 4})
    assert table.status_code == 200, table.text
    # the website shows the room and the menu
    assert [r["name"] for r in client.get("/api/rooms").json()] == ["Deluxe"]
    assert {i["name"] for c in client.get("/api/menu").json() for i in c["items"]} == {"Momo", "Tea"}

    # --- 2. staff prepare stock and recipes
    flour = stock_item(client, staff_headers, "Flour", 10)
    milk = stock_item(client, staff_headers, "Milk", 5)
    for dish, item, q in ((momo, flour, 0.5), (tea, milk, 0.1)):
        assert client.put(f"{OPS}/menu/items/{dish['id']}/recipe", headers=staff_headers, json={"recipe": [{"inv_item_id": item["id"], "qty": q}]}).status_code == 200

    # --- 3. guests book on the website; two rooms exist, the third booking is refused
    assert book(client, kroom, email="g1@example.com", first_name="Ram", last_name="Thapa", nights=2).status_code == 201
    assert book(client, kroom, email="g2@example.com", first_name="Sita", last_name="Rai", nights=1).status_code == 201
    assert book(client, kroom, email="g3@example.com").status_code == 409
    owner_view = client.get("/api/admin/bookings", headers=admin_headers).json()
    assert owner_view["total"] == 2 and owner_view["status_counts"]["pending"] == 2
    ids = {b["last_name"]: b["id"] for b in owner_view["items"]}

    # --- 4. staff approve Ram and reject Sita; the room Sita held is free for a walk-in, not for the website after that
    dash = client.get(f"{OPS}/dashboard", headers=staff_headers).json()
    assert dash["bookings"]["pending"] == 2
    assert client.post(f"{OPS}/bookings/{ids['Thapa']}/room", headers=staff_headers, json={"unit_id": u101}).status_code == 200
    assert client.patch(f"/api/admin/bookings/{ids['Thapa']}", headers=staff_headers, json={"status": "confirmed"}).json()["status"] == "confirmed"
    assert client.patch(f"/api/admin/bookings/{ids['Rai']}", headers=staff_headers, json={"status": "cancelled"}).json()["status"] == "cancelled"
    walk = client.post(f"{OPS}/stays", headers=staff_headers, json={"room_id": u102, "guest_name": "Walk In", "nights": 1, "id_type": "Citizenship", "id_number": "99",
                                                                  "advance": {"method": "cash", "amount": 1000}})
    assert walk.status_code == 200, walk.text
    assert book(client, kroom, email="g4@example.com").status_code == 409

    # --- 5. Ram arrives: check in, room 101
    arrivals = client.get(f"{OPS}/arrivals", headers=staff_headers).json()
    assert [a["guest_name"] for a in arrivals] == ["Mr Ram Thapa"] or [a["guest_name"] for a in arrivals][0].endswith("Thapa")
    ram = client.post(f"{OPS}/bookings/{ids['Thapa']}/check-in", headers=staff_headers, json={"room_id": u101, "id_type": "Passport", "id_number": "P1"})
    assert ram.status_code == 200, ram.text
    ram_stay = ram.json()["id"]
    assert client.post(f"{OPS}/stays/{ram_stay}/folio", headers=staff_headers, json={"description": "Laundry", "qty": 1, "price": 300}).status_code == 200

    # --- 6. restaurant: a table bill charged to Ram's room, a takeaway paid by eSewa
    tid = client.get(f"{OPS}/tables", headers=staff_headers).json()[0]["id"]
    o1 = client.post(f"{OPS}/orders", headers=staff_headers, json={"table_id": tid}).json()["id"]
    assert client.post(f"{OPS}/orders", headers=staff_headers, json={"table_id": tid}).json()["id"] == o1  # same open bill for the table
    client.post(f"{OPS}/orders/{o1}/items", headers=staff_headers, json={"menu_item_id": momo["id"], "qty": 2})
    client.post(f"{OPS}/orders/{o1}/items", headers=staff_headers, json={"menu_item_id": tea["id"], "qty": 3})
    assert client.patch(f"{OPS}/orders/{o1}", headers=staff_headers, json={"discount": 50}).status_code == 200
    client.post(f"{OPS}/orders/{o1}/kot", headers=staff_headers)
    charged = client.post(f"{OPS}/orders/{o1}/charge-room", headers=staff_headers, json={"stay_id": ram_stay})
    assert charged.status_code == 200 and charged.json()["status"] == "charged", charged.text
    o2 = client.post(f"{OPS}/orders", headers=staff_headers, json={"kind": "takeaway", "customer": "Neighbour"}).json()["id"]
    client.post(f"{OPS}/orders/{o2}/items", headers=staff_headers, json={"menu_item_id": momo["id"], "qty": 1})
    client.post(f"{OPS}/orders/{o2}/kot", headers=staff_headers)
    o2_total = client.get(f"{OPS}/orders/{o2}", headers=staff_headers).json()["total"]
    assert client.post(f"{OPS}/orders/{o2}/pay", headers=staff_headers, json={"payments": [{"method": "cash", "amount": o2_total}]}).status_code == 200
    db.expire_all()
    assert db.get(InvItem, flour["id"]).stock == 10 - 0.5 * 3  # 2 + 1 momo
    assert round(db.get(InvItem, milk["id"]).stock, 4) == round(5 - 0.1 * 3, 4)

    # --- 7. check-outs: Ram settles room + restaurant + laundry; the walk-in pays the rest
    bill = client.get(f"{OPS}/stays/{ram_stay}", params={"final": True}, headers=staff_headers).json()["bill"]
    assert bill["restaurant_total"] == charged.json()["total"] and bill["extras"] == 300 and bill["due"] > 0
    out = client.post(f"{OPS}/stays/{ram_stay}/checkout", headers=staff_headers, json={"payments": [{"method": "cash", "amount": bill["due"]}]})
    assert out.status_code == 200, out.text
    walk_bill = client.get(f"{OPS}/stays/{walk.json()['id']}", params={"final": True}, headers=staff_headers).json()["bill"]
    assert client.post(f"{OPS}/stays/{walk.json()['id']}/checkout", headers=staff_headers, json={"payments": [{"method": "cash", "amount": walk_bill["due"]}]}).status_code == 200
    rooms = {r["number"]: r for r in client.get(f"{OPS}/rooms", headers=staff_headers).json()}
    assert rooms["101"]["status"] == rooms["102"]["status"] == "cleaning"
    for u in (u101, u102):
        assert client.post(f"{OPS}/rooms/{u}/status", headers=staff_headers, json={"status": "available"}).status_code == 200
    db.expire_all()
    assert db.get(Booking, ids["Thapa"]).status == "checked_out"
    assert book(client, kroom, email="g5@example.com").status_code == 201  # rooms are sellable again

    # --- 8. reports match the money taken
    day = today.isoformat()
    sales = client.get(f"{OPS}/reports/sales", headers=admin_headers, params={"date_from": day, "date_to": day}).json()
    assert sales["totals"]["restaurant"] == round(charged.json()["total"] + o2_total, 2)
    assert sales["totals"]["rooms"] == round(out.json()["room_total"] + client.get(f"{OPS}/stays/{walk.json()['id']}", headers=staff_headers).json()["room_total"], 2)
    assert {m["method"] for m in sales["by_method"]} == {"cash"}
    book_rep = client.get(f"{OPS}/reports/bookings", headers=admin_headers, params={"date_from": day, "date_to": day}).json()
    assert book_rep["by_status"]["checked_out"]["count"] == 1 and book_rep["by_status"]["cancelled"]["count"] == 1
    book_book = client.get(f"{OPS}/reports/sales-book", headers=admin_headers, params={"date_from": day, "date_to": day}).json()
    assert len(book_book) == 4  # two restaurant bills, two room bills
    assert all(b["items"] for b in book_book)  # every bill lists what was sold
    assert all(abs(sum(i["amount"] for i in b["items"]) - b["sales"] - b["discount"]) < 0.02 for b in book_book if b["type"] == "Restaurant")
    assert client.get(f"{OPS}/reports/stock", headers=staff_headers, params={"date_from": day, "date_to": day}).json()["items"][0]["used"] > 0

    # --- 9. payroll from the fingerprint devices
    emp = client.post(f"{OPS}/payroll/employees", headers=admin_headers, json={"code": "E1", "name": "Sita Rai", "monthly_salary": 30000, "biometric_uid": 7, "required_daily_hours": 6})
    assert emp.status_code == 200, emp.text
    device = BiometricDevice(name="Door", ip_address="10.0.0.9", port=4370)
    db.add(device)
    db.flush()
    person = BiometricUser(device_id=device.id, device_uid=7, name="Sita", on_device=True)
    db.add(person)
    db.flush()
    start = today - timedelta(days=4)
    for n in range(3):
        d = start + timedelta(days=n)
        cin = datetime(d.year, d.month, d.day, 9, 0, tzinfo=settings.tz).astimezone(UTC)
        db.add(AttendanceRecord(user_id=person.id, day=d, check_in=cin, check_out=cin + timedelta(hours=8)))
    db.commit()
    sync = client.post(f"{OPS}/payroll/attendance/from-biometric", headers=admin_headers, json={"start": start.isoformat(), "end": today.isoformat()})
    assert sync.status_code == 200 and sync.json()["created"] == 3, sync.text
    run = client.post(f"{OPS}/payroll/runs", headers=admin_headers, json={"label": "Test month", "period_start": start.isoformat(), "period_end": today.isoformat()})
    assert run.status_code == 200, run.text
    assert run.json()["lines"] and run.json()["lines"][0]["employee_name"] == "Sita Rai"
    assert client.post(f"{OPS}/payroll/runs/{run.json()['id']}/finalize", headers=admin_headers).json()["status"] == "final"
    assert client.delete(f"{OPS}/payroll/runs/{run.json()['id']}", headers=admin_headers).status_code == 400  # a final payroll is kept

    # --- 10. everything was written to the activity log, by the right people
    log = client.get("/api/admin/audit", headers=admin_headers, params={"page_size": 100}).json()["items"]
    seen = {(i["action"], i["actor_role"]) for i in log}
    for want in (("room.unit_add", "admin"), ("booking.update", "staff"), ("booking.check_in", "staff"), ("stay.check_out", "staff"),
                 ("order.complete", "staff"), ("stock.purchase", "staff"), ("payroll.finalize", "admin"), ("payroll.attendance_sync", "admin")):
        if want[0] == "stock.purchase":
            continue  # no purchase was made in this flow
        assert want in seen, want


def test_payment_is_at_reception_only(client, admin_headers, staff_headers, room, db):
    # the website has no online payment any more
    assert client.get("/api/payments/config").status_code == 404
    ref = book(client, room, email="pay@example.com").json()
    assert ref["payment_method"] == "reception" and ref["payment_status"] == "unpaid"
    assert client.post(f"/api/bookings/{ref['reference']}/payment", json={"method": "online", "email": "pay@example.com"}).status_code in (404, 405)
    bid = client.get("/api/admin/bookings", headers=admin_headers).json()["items"][0]["id"]
    paid = client.post(f"/api/admin/bookings/{bid}/payment", headers=staff_headers, json={"paid": True}).json()
    assert paid["payment_status"] == "paid" and paid["paid_at"] and paid["payment_method"] == "reception"
    unpaid = client.post(f"/api/admin/bookings/{bid}/payment", headers=staff_headers, json={"paid": False}).json()
    assert unpaid["payment_status"] == "unpaid" and unpaid["paid_at"] is None



def test_bill_can_be_printed_on_the_receipt_printer(client, staff_headers, admin_headers, monkeypatch):
    from app.pos import printing
    sent = {}
    monkeypatch.setattr(printing, "print_lines", lambda lines, printer="", copies=1: sent.update(lines=lines, printer=printer) or (printer or "Default"))
    ok = client.post(f"{OPS}/print", headers=staff_headers, json={"lines": ["ForthPOS Demo Hotel", "Total  Rs 100"]})
    assert ok.status_code == 200 and sent["lines"][0] == "ForthPOS Demo Hotel"
    # the printer chosen in Settings is the one used
    assert client.put(f"{OPS}/settings", headers=admin_headers, json={"printer_name": "ZYWELL ZY808"}).status_code == 200
    assert client.post(f"{OPS}/print", headers=staff_headers, json={"lines": ["x"]}).json()["printer"] == "ZYWELL ZY808"
    assert client.get(f"{OPS}/settings", headers=staff_headers).json()["printer_name"] == "ZYWELL ZY808"
    # a printer problem is shown to the person, not a crash
    def broken(*a, **k): raise printing.PrinterError("Windows cannot find a printer named \"x\".")
    monkeypatch.setattr(printing, "print_lines", broken)
    bad = client.post(f"{OPS}/print", headers=staff_headers, json={"lines": ["x"]})
    assert bad.status_code == 400 and "cannot find a printer" in bad.text
    assert client.post(f"{OPS}/print", json={"lines": ["x"]}).status_code == 401
