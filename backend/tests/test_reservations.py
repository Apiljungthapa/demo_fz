"""Reservations at the front desk: giving a booking its numbered room in advance (any floor), bookings taken by phone,
changing dates, no-shows, the hotel's check-in / check-out times, the room board, and the history of each booking."""
from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest

from app.core.config import settings
from app.core.ratelimit import booking_limiter
from app.models import Booking, SeasonalRate, Stay
from app.pos.core import now
from tests.conftest import guest, make_room, stay
from tests.test_permissions import add, sign_in

OPS = "/api/admin/pos"


def units(client, headers, room, *numbers_and_floors):
    ids = {}
    for number, floor in numbers_and_floors:
        res = client.post(f"{OPS}/rooms", headers=headers, json={"number": number, "room_type_id": room.id, "floor": floor})
        assert res.status_code == 200, res.text
        ids[number] = res.json()["id"]
    return ids


def web_booking(client, room, start=3, nights=2, first="Asha", email="asha@example.com", expect=201, **kw):
    booking_limiter.reset()
    check_in, check_out = stay(start_in_days=start, nights=nights)
    res = client.post("/api/bookings", json={"room_id": room.id, "check_in": check_in, "check_out": check_out,
                                             **guest(first_name=first, email=email, guests=1, **kw)})
    assert res.status_code == expect, res.text
    return res.json()


def booking_id(db, reference):
    db.expire_all()
    return db.query(Booking).filter_by(reference=reference).one().id


def day(n):
    return (settings.today() + timedelta(days=n)).isoformat()


def test_a_booking_gets_a_numbered_room_on_any_floor_and_that_room_is_then_reserved(client, admin_headers, staff_headers, db, room):
    ids = units(client, admin_headers, room, ("101", 1), ("201", 2))
    a = booking_id(db, web_booking(client, room)["reference"])

    # every room of the booked type, floor by floor, is offered
    opts = client.get(f"{OPS}/bookings/{a}/rooms", headers=staff_headers).json()
    assert [(r["number"], r["floor"], r["free"]) for r in opts["rooms"]] == [("101", 1, True), ("201", 2, True)]
    assert opts["can_assign"] is True and opts["unit_id"] is None

    got = client.post(f"{OPS}/bookings/{a}/room", headers=staff_headers, json={"unit_id": ids["201"]})
    assert got.status_code == 200, got.text
    assert got.json()["unit_number"] == "201"
    assert any("Reserved room 201" in h["summary"] for h in got.json()["history"])
    # the Bookings page shows the room too
    assert client.get(f"/api/admin/bookings/{a}", headers=admin_headers).json()["unit_number"] == "201"

    # a second guest on the same nights cannot take room 201, only 101
    b = booking_id(db, web_booking(client, room, first="Dil", email="dil@example.com")["reference"])
    opts = {r["number"]: r for r in client.get(f"{OPS}/bookings/{b}/rooms", headers=staff_headers).json()["rooms"]}
    assert opts["201"]["free"] is False and "reserved for Ms Asha Rao" in opts["201"]["reason"]
    assert opts["101"]["free"] is True
    refused = client.post(f"{OPS}/bookings/{b}/room", headers=staff_headers, json={"unit_id": ids["201"]})
    assert refused.status_code == 409 and "reserved for Ms Asha Rao" in refused.json()["detail"]
    assert client.post(f"{OPS}/bookings/{b}/room", headers=staff_headers, json={"unit_id": ids["101"]}).status_code == 200

    # both rooms are now held: the website refuses a third guest, and the board says nothing is left
    web_booking(client, room, first="Ram", email="ram@example.com", expect=409)
    board = client.get(f"{OPS}/reservations", headers=staff_headers).json()
    assert {x["reference"]: x["unit_number"] for x in board["bookings"]} == {
        db.get(Booking, a).reference: "201", db.get(Booking, b).reference: "101"}
    kind = next(t for t in board["types"] if t["id"] == room.id)
    assert kind["free"][day(3)] == 0 and kind["free"][day(5)] == 2

    # moving Asha to 101 clashes with Dil; taking 201 back frees it
    assert client.post(f"{OPS}/bookings/{a}/room", headers=staff_headers, json={"unit_id": ids["101"]}).status_code == 409
    back = client.post(f"{OPS}/bookings/{a}/room", headers=staff_headers, json={"unit_id": None}).json()
    assert back["unit_number"] is None and any("Took room 201 back" in h["summary"] for h in back["history"])

    # a numbered room of another type is refused
    other = make_room(db, name="Suite", slug="suite", quantity=1)
    suite = units(client, admin_headers, other, ("301", 3))["301"]
    assert client.post(f"{OPS}/bookings/{a}/room", headers=staff_headers, json={"unit_id": suite}).status_code == 400

    # a room reserved for someone cannot be switched to another type
    edit = client.put(f"{OPS}/rooms/{ids['101']}", headers=admin_headers, json={"number": "101", "room_type_id": other.id, "floor": 1})
    assert edit.status_code == 400 and "reserved" in edit.json()["detail"]


def test_a_booking_is_confirmed_only_with_a_room_number(client, admin_headers, staff_headers, db, room):
    ids = units(client, admin_headers, room, ("101", 1), ("102", 1))
    a = booking_id(db, web_booking(client, room)["reference"])

    # no room kept yet: confirming is refused, on the Bookings page and at the front desk alike
    for res in (client.patch(f"/api/admin/bookings/{a}", headers=staff_headers, json={"status": "confirmed"}),
                client.post(f"{OPS}/bookings/{a}/status", headers=staff_headers, json={"status": "confirmed"})):
        assert res.status_code == 409 and "room number" in res.json()["detail"]
    client.post(f"{OPS}/bookings/{a}/room", headers=staff_headers, json={"unit_id": ids["101"]})
    ok = client.post(f"{OPS}/bookings/{a}/status", headers=staff_headers, json={"status": "confirmed"})
    assert ok.status_code == 200 and (ok.json()["status"], ok.json()["unit_number"]) == ("confirmed", "101")

    # a confirmed booking keeps a room: it can move to another one, not drop it
    drop = client.post(f"{OPS}/bookings/{a}/room", headers=staff_headers, json={"unit_id": None})
    assert drop.status_code == 409 and "keeps a room number" in drop.json()["detail"]
    assert client.post(f"{OPS}/bookings/{a}/room", headers=staff_headers, json={"unit_id": ids["102"]}).json()["unit_number"] == "102"

    # another room type: the room goes back and the booking waits for a room of the new type
    suite = make_room(db, name="Suite", slug="suite", price_per_night=Decimal("6000"), quantity=1, capacity=3)
    moved = client.patch(f"{OPS}/bookings/{a}", headers=staff_headers, json={"room_type_id": suite.id}).json()
    assert (moved["status"], moved["unit_number"]) == ("pending", None)
    assert "back to waiting" in moved["history"][-1]["summary"]

    # taken at the desk: confirmed needs a room; without one it is saved as waiting
    body = {"room_type_id": room.id, "check_in": day(10), "check_out": day(11), "first_name": "Hari", "phone": "9840012345"}
    refused = client.post(f"{OPS}/reservations", headers=staff_headers, json={**body, "status": "confirmed"})
    assert refused.status_code == 400 and "room number" in refused.json()["detail"]
    assert client.post(f"{OPS}/reservations", headers=staff_headers, json=body).json()["status"] == "pending"
    sita = client.post(f"{OPS}/reservations", headers=staff_headers, json={**body, "first_name": "Sita", "unit_id": ids["101"]}).json()
    assert (sita["status"], sita["unit_number"]) == ("confirmed", "101")

    # a check-in undone (a mistake): the booking is confirmed again, with the same room still kept for the guest
    dil = booking_id(db, web_booking(client, room, start=0, nights=1, first="Dil", email="dil@example.com")["reference"])
    client.post(f"{OPS}/bookings/{dil}/room", headers=staff_headers, json={"unit_id": ids["102"]})
    client.post(f"{OPS}/bookings/{dil}/status", headers=staff_headers, json={"status": "confirmed"})
    st = client.post(f"{OPS}/bookings/{dil}/check-in", headers=staff_headers, json={"room_id": ids["102"]})
    assert st.status_code == 200, st.text
    assert client.post(f"{OPS}/stays/{st.json()['id']}/cancel", headers=staff_headers, json={"reason": "wrong guest"}).status_code == 200
    again = client.get(f"{OPS}/bookings/{dil}", headers=staff_headers).json()
    assert (again["status"], again["unit_number"]) == ("confirmed", "102")


def test_a_guest_still_in_the_room_past_their_leaving_time_holds_it_until_checked_out(client, admin_headers, staff_headers, db, room):
    """Nobody can sell or give away a room someone is still in: past their leaving time they hold it tonight as well."""
    ids = units(client, admin_headers, room, ("101", 1), ("102", 1))
    walk = client.post(f"{OPS}/stays", headers=staff_headers, json={"room_id": ids["101"], "guest_name": "Bikash", "nights": 1}).json()
    asha = booking_id(db, web_booking(client, room, start=0, nights=1)["reference"])
    client.post(f"{OPS}/bookings/{asha}/room", headers=staff_headers, json={"unit_id": ids["102"]})
    client.post(f"{OPS}/bookings/{asha}/status", headers=staff_headers, json={"status": "confirmed"})
    asha_stay = client.post(f"{OPS}/bookings/{asha}/check-in", headers=staff_headers, json={"room_id": ids["102"]}).json()

    # a day later: both were due to leave a minute ago and are still in their rooms
    yesterday, late = settings.today() - timedelta(days=1), now() - timedelta(minutes=1)
    for sid in (walk["id"], asha_stay["id"]):
        db.query(Stay).filter_by(id=sid).update({"checkin_at": datetime.combine(yesterday, time(15, 0)), "expected_checkout": late})
    db.query(Booking).filter_by(id=asha).update({"check_in": yesterday, "check_out": settings.today()})
    db.commit()
    tonight = {"check_in": day(0), "check_out": day(1)}

    # the website, the front desk's board and a walk-in all see both rooms as taken tonight
    q = client.get(f"/api/rooms/{room.id}/quote", params=tonight).json()
    assert (q["available"], q["units_left"]) == (False, 0)
    web_booking(client, room, start=0, nights=1, first="Ram", email="ram@example.com", expect=409)
    kind = next(t for t in client.get(f"{OPS}/reservations", headers=staff_headers).json()["types"] if t["id"] == room.id)
    assert kind["free"][day(0)] == 0
    rooms = {r["number"]: r for r in client.get(f"{OPS}/rooms", headers=staff_headers).json()}
    assert rooms["101"]["stay"]["overdue"] is True

    # putting someone into the room says who is still in it and what to do
    blocked = client.post(f"{OPS}/stays", headers=staff_headers, json={"room_id": ids["101"], "guest_name": "Ram", "nights": 1})
    assert blocked.status_code == 400
    assert "Bikash is still in the room, past their leaving time" in blocked.json()["detail"] and "Check them out" in blocked.json()["detail"]

    # each one checked out gives a room back at once
    for sid, left in ((asha_stay["id"], 1), (walk["id"], 2)):
        due = client.get(f"{OPS}/stays/{sid}", params={"final": True}, headers=staff_headers).json()["bill"]["due"]
        out = client.post(f"{OPS}/stays/{sid}/checkout", headers=staff_headers, json={"payments": [{"method": "cash", "amount": due}] if due > 0 else []})
        assert out.status_code == 200, out.text
        assert client.get(f"/api/rooms/{room.id}/quote", params=tonight).json()["units_left"] == left


def test_a_reserved_room_is_not_given_to_a_walk_in_or_by_a_longer_stay_or_a_room_change(client, admin_headers, staff_headers, db, room):
    ids = units(client, admin_headers, room, ("101", 1), ("102", 1), ("103", 1))
    arriving = booking_id(db, web_booking(client, room, start=0, nights=2)["reference"])
    client.post(f"{OPS}/bookings/{arriving}/room", headers=staff_headers, json={"unit_id": ids["101"]})
    client.patch(f"/api/admin/bookings/{arriving}", headers=staff_headers, json={"status": "confirmed"})
    later = booking_id(db, web_booking(client, room, start=2, nights=2, first="Dil", email="dil@example.com")["reference"])
    client.post(f"{OPS}/bookings/{later}/room", headers=staff_headers, json={"unit_id": ids["102"]})

    walk = client.post(f"{OPS}/stays", headers=staff_headers, json={"room_id": ids["101"], "guest_name": "Walk In", "nights": 1})
    assert walk.status_code == 409 and "reserved for Ms Asha Rao" in walk.json()["detail"]
    # room 102 is free tonight and tomorrow, but reserved for Dil from the day after
    long = client.post(f"{OPS}/stays", headers=staff_headers, json={"room_id": ids["102"], "guest_name": "Walk In", "nights": 3})
    assert long.status_code == 409 and "reserved for Ms Dil Rao" in long.json()["detail"]
    short = client.post(f"{OPS}/stays", headers=staff_headers, json={"room_id": ids["102"], "guest_name": "Walk In", "nights": 2})
    assert short.status_code == 200, short.text
    longer = client.patch(f"{OPS}/stays/{short.json()['id']}", headers=staff_headers, json={"extend_nights": 1})
    assert longer.status_code == 409
    # and a guest cannot be moved into a reserved room
    moved = client.post(f"{OPS}/stays/{short.json()['id']}/move", headers=staff_headers, json={"room_id": ids["101"]})
    assert moved.status_code == 409 and "reserved" in moved.json()["detail"]

    # the booked guest checks in to the room kept for them
    st = client.post(f"{OPS}/bookings/{arriving}/check-in", headers=staff_headers, json={"room_id": ids["101"]})
    assert st.status_code == 200, st.text
    detail = client.get(f"{OPS}/bookings/{arriving}", headers=staff_headers).json()
    assert detail["status"] == "checked_in" and detail["stay"]["room_number"] == "101"
    assert [h["action"] for h in detail["history"]][-2:] == ["booking.room", "booking.check_in"] or "booking.check_in" in [h["action"] for h in detail["history"]]


def test_a_reservation_taken_by_phone(client, admin_headers, staff_headers, db, room):
    ids = units(client, admin_headers, room, ("101", 1), ("102", 2))
    db.add(SeasonalRate(room_id=room.id, name="Dashain", start_date=settings.today() + timedelta(days=4),
                        end_date=settings.today() + timedelta(days=10), price_per_night=Decimal("4000")))
    db.commit()
    body = {"room_type_id": room.id, "unit_id": ids["102"], "check_in": day(3), "check_out": day(6), "guests": 2, "title": "Mr",
            "first_name": "Hari", "last_name": "Thapa", "phone": "98400 12345", "source": "phone", "arrival_time": "18:30",
            "special_requests": "Ground floor if possible"}

    q = client.get(f"{OPS}/reservations/quote", headers=staff_headers,
                   params={"room_type_id": room.id, "check_in": day(3), "check_out": day(6)}).json()
    assert [n["price"] for n in q["nights"]] == ["2500.00", "4000.00", "4000.00"] and q["total"] == 10500
    assert [n["offer"] for n in q["nights"]] == [None, "Dashain", "Dashain"] and q["rooms_left"] == 2
    assert {u["number"] for u in q["free_units"] if u["free"]} == {"101", "102"}

    res = client.post(f"{OPS}/reservations", headers=staff_headers, json=body)
    assert res.status_code == 200, res.text
    r = res.json()
    assert (r["status"], r["source"], r["email"], r["unit_number"], r["arrival_time"], r["total"]) == ("confirmed", "phone", "", "102", "18:30", 10500)
    assert r["created_by"] == "Front desk" and r["guest_name"] == "Mr Hari Thapa" and r["nights"] == 3
    assert "New reservation" in r["history"][0]["summary"] and "phone call" in r["history"][0]["summary"]
    # it is a booking like any other: on the Bookings page, and it holds a room for the website
    page = client.get("/api/admin/bookings", headers=admin_headers, params={"q": "Thapa"}).json()["items"]
    assert page[0]["source"] == "phone" and page[0]["unit_number"] == "102" and page[0]["arrival_time"] == "18:30"
    # it is not announced as a new website booking
    assert client.get("/api/admin/alerts/bookings", headers=admin_headers, params={"after_id": 0}).json()["new_count"] == 0

    # an agreed rate replaces the price list; "pending" keeps it waiting for approval
    agreed = client.post(f"{OPS}/reservations", headers=staff_headers, json={**body, "unit_id": None, "first_name": "Sita", "rate": 2000,
                                                                              "status": "pending", "paid": True, "email": "Sita@Example.com"})
    assert agreed.status_code == 200, agreed.text
    assert (agreed.json()["total"], agreed.json()["status"], agreed.json()["payment_status"], agreed.json()["email"]) == (6000, "pending", "paid", "sita@example.com")
    # both rooms are taken on those nights now
    full = client.post(f"{OPS}/reservations", headers=staff_headers, json={**body, "unit_id": None, "first_name": "Gita"})
    assert full.status_code == 409 and "All Double room rooms are taken" in full.json()["detail"]

    bad = {"check_in": day(-1), "guests": 5, "phone": "12", "email": "not-an-email", "arrival_time": "25:99"}
    for key, value in bad.items():
        res = client.post(f"{OPS}/reservations", headers=staff_headers, json={**body, "check_in": day(20), "check_out": day(21), "unit_id": None, key: value})
        assert res.status_code in (400, 422), (key, res.text)

    # a waiter cannot take reservations; reception can
    add(client, admin_headers, "waiter")
    waiter = sign_in(client, "waiter")
    assert client.post(f"{OPS}/reservations", headers=waiter, json=body).status_code == 403
    assert client.get(f"{OPS}/reservations", headers=waiter).status_code == 403


def test_changing_the_dates_keeps_the_booked_price_for_the_nights_that_stay(client, admin_headers, staff_headers, db, room):
    ids = units(client, admin_headers, room, ("101", 1), ("102", 1))
    a = booking_id(db, web_booking(client, room, start=3, nights=2)["reference"])  # 2 nights at 2,500
    db.add(SeasonalRate(room_id=room.id, name="Peak", start_date=settings.today(), end_date=settings.today() + timedelta(days=30),
                        price_per_night=Decimal("4000")))
    db.commit()
    longer = client.patch(f"{OPS}/bookings/{a}", headers=staff_headers, json={"check_out": day(6)})
    assert longer.status_code == 200, longer.text
    assert [n["price"] for n in longer.json()["price_breakdown"]] == ["2500.00", "2500.00", "4000.00"]
    assert longer.json()["total"] == 9000 and longer.json()["nights"] == 3
    assert "dates" in longer.json()["history"][-1]["summary"] and "price Rs 5,000 → Rs 9,000" in longer.json()["history"][-1]["summary"]

    # a paid booking does not silently change price
    client.post(f"{OPS}/bookings/{a}/payment", headers=staff_headers, json={"paid": True})
    assert client.patch(f"{OPS}/bookings/{a}", headers=staff_headers, json={"check_out": day(7)}).status_code == 409
    # contact details and arrival time can still change
    ok = client.patch(f"{OPS}/bookings/{a}", headers=staff_headers, json={"phone": "9851000000", "arrival_time": "20:15", "guests": 2})
    assert ok.status_code == 200 and ok.json()["arrival_time"] == "20:15" and ok.json()["guests"] == 2
    client.post(f"{OPS}/bookings/{a}/payment", headers=staff_headers, json={"paid": False})

    # with a reserved room, new dates that clash with another guest in that room are refused
    client.post(f"{OPS}/bookings/{a}/room", headers=staff_headers, json={"unit_id": ids["101"]})
    b = booking_id(db, web_booking(client, room, start=6, nights=2, first="Dil", email="dil@example.com")["reference"])
    client.post(f"{OPS}/bookings/{b}/room", headers=staff_headers, json={"unit_id": ids["101"]})
    clash = client.patch(f"{OPS}/bookings/{a}", headers=staff_headers, json={"check_out": day(7)})
    assert clash.status_code == 409 and "Take room 101 back" in clash.json()["detail"]

    # another room type: the reserved room goes back, the nights are priced from the new type
    suite = make_room(db, name="Suite", slug="suite", price_per_night=Decimal("6000"), quantity=1, capacity=3)
    moved = client.patch(f"{OPS}/bookings/{a}", headers=staff_headers, json={"room_type_id": suite.id})
    assert moved.status_code == 200, moved.text
    assert moved.json()["room_type"] == "Suite" and moved.json()["unit_number"] is None and moved.json()["total"] == 18000
    # dates cannot move into the past, and a checked-in booking is changed on its bill instead
    assert client.patch(f"{OPS}/bookings/{a}", headers=staff_headers, json={"check_in": day(-1)}).status_code == 400


def test_no_show_gives_the_room_back_and_can_be_undone(client, admin_headers, staff_headers, db, room):
    ids = units(client, admin_headers, room, ("101", 1))
    future = booking_id(db, web_booking(client, room, start=1, nights=1)["reference"])
    client.post(f"{OPS}/bookings/{future}/room", headers=staff_headers, json={"unit_id": ids["101"]})
    client.patch(f"/api/admin/bookings/{future}", headers=staff_headers, json={"status": "confirmed"})
    early = client.post(f"{OPS}/bookings/{future}/status", headers=staff_headers, json={"status": "no_show"})
    assert early.status_code == 409 and "arrival day" in early.json()["detail"]
    assert "no_show" not in client.get(f"/api/admin/bookings/{future}", headers=admin_headers).json()["allowed_statuses"]
    client.post(f"{OPS}/bookings/{future}/status", headers=staff_headers, json={"status": "cancelled", "reason": "Changed plans"})

    today_b = booking_id(db, web_booking(client, room, start=0, nights=1, first="Dil", email="dil@example.com")["reference"])
    client.post(f"{OPS}/bookings/{today_b}/room", headers=staff_headers, json={"unit_id": ids["101"]})
    client.patch(f"/api/admin/bookings/{today_b}", headers=staff_headers, json={"status": "confirmed"})
    assert "no_show" in client.get(f"/api/admin/bookings/{today_b}", headers=admin_headers).json()["allowed_statuses"]
    gone = client.post(f"{OPS}/bookings/{today_b}/status", headers=staff_headers, json={"status": "no_show", "reason": "Did not answer the phone"})
    assert gone.status_code == 200, gone.text
    g = gone.json()
    assert (g["status"], g["unit_number"], g["status_note"]) == ("no_show", None, "Did not answer the phone")
    assert "room 101 given back" in g["history"][-1]["summary"]

    # the room is free again: someone else books it
    other = booking_id(db, web_booking(client, room, start=0, nights=1, first="Ram", email="ram@example.com")["reference"])
    # the first guest turns up after all. The room was given back, so the booking reopens as waiting (not straight to
    # confirmed); here the only room is taken by then
    assert client.get(f"/api/admin/bookings/{today_b}", headers=admin_headers).json()["allowed_statuses"] == ["pending", "cancelled"]
    assert client.post(f"{OPS}/bookings/{today_b}/status", headers=staff_headers, json={"status": "confirmed"}).status_code == 409
    late = client.post(f"{OPS}/bookings/{today_b}/status", headers=staff_headers, json={"status": "pending"})
    assert late.status_code == 409
    client.patch(f"/api/admin/bookings/{other}", headers=admin_headers, json={"status": "cancelled", "reason": "Duplicate"})
    assert client.get(f"/api/admin/bookings/{other}", headers=admin_headers).json()["status_note"] == "Duplicate"
    assert client.post(f"{OPS}/bookings/{today_b}/status", headers=staff_headers, json={"status": "pending"}).json()["status"] == "pending"
    client.post(f"{OPS}/bookings/{today_b}/room", headers=staff_headers, json={"unit_id": ids["101"]})
    assert client.post(f"{OPS}/bookings/{today_b}/status", headers=staff_headers, json={"status": "confirmed"}).json()["status"] == "confirmed"
    # the Bookings page counts no-shows on their own
    counts = client.get("/api/admin/bookings", headers=admin_headers).json()["status_counts"]
    assert counts["no_show"] == 0 and counts["cancelled"] == 2


def test_check_in_and_check_out_times_and_extending_a_booked_stay(client, admin_headers, staff_headers, db, room):
    ids = units(client, admin_headers, room, ("101", 1))
    assert client.put(f"{OPS}/settings", headers=admin_headers, json={"checkin_time": "25:00"}).status_code == 400
    saved = client.put(f"{OPS}/settings", headers=admin_headers, json={"checkin_time": "13:00", "checkout_time": "11:00"}).json()
    assert (saved["checkin_time"], saved["checkout_time"]) == ("13:00", "11:00")
    board = client.get(f"{OPS}/reservations", headers=staff_headers).json()
    assert (board["checkin_time"], board["checkout_time"]) == ("13:00", "11:00")

    b = booking_id(db, web_booking(client, room, start=0, nights=1)["reference"])
    client.post(f"{OPS}/bookings/{b}/room", headers=staff_headers, json={"unit_id": ids["101"]})
    client.patch(f"/api/admin/bookings/{b}", headers=staff_headers, json={"status": "confirmed"})
    st = client.post(f"{OPS}/bookings/{b}/check-in", headers=staff_headers, json={"room_id": ids["101"]}).json()
    assert st["expected_checkout"].endswith("T11:00:00")
    # the guest stays a night longer: the booking follows, so the website cannot sell that night again
    assert client.patch(f"{OPS}/stays/{st['id']}", headers=staff_headers, json={"extend_nights": 1}).status_code == 200
    db.expire_all()
    assert db.get(Booking, b).check_out == settings.today() + timedelta(days=2)
    web_booking(client, room, start=1, nights=1, first="Dil", email="dil@example.com", expect=409)


def test_the_board_lists_arrivals_guests_in_house_and_old_bookings_never_checked_in(client, admin_headers, staff_headers, db, room):
    ids = units(client, admin_headers, room, ("101", 1), ("102", 1))
    stale = booking_id(db, web_booking(client, room, start=0, nights=1)["reference"])
    db.query(Booking).filter_by(id=stale).update({"check_in": settings.today() - timedelta(days=3), "check_out": settings.today() - timedelta(days=1),
                                                  "status": "confirmed"})
    db.commit()
    walk = client.post(f"{OPS}/stays", headers=staff_headers, json={"room_id": ids["102"], "guest_name": "Walk In", "nights": 1}).json()
    board = client.get(f"{OPS}/reservations", headers=staff_headers, params={"days": 7}).json()
    assert [s["reference"] for s in board["stale"]] == [db.get(Booking, stale).reference]
    assert [(s["id"], s["room_number"], s["status"]) for s in board["stays"]] == [(walk["id"], "102", "in")]
    assert [u["number"] for u in board["units"]] == ["101", "102"] and len(board["types"][0]["free"]) == 7
    assert board["types"][0]["free"][day(0)] == 1  # the walk-in holds one of the two rooms tonight

    detail = client.get(f"{OPS}/bookings/{stale}", headers=staff_headers).json()
    assert detail["can_check_in"] is False and "no_show" in detail["allowed_statuses"]


@pytest.mark.parametrize("who", ["owner", "reception"])
def test_bookings_or_front_desk_people_can_use_reservations(client, admin_headers, room, who):
    headers = admin_headers
    if who != "owner":
        add(client, admin_headers, who)
        headers = sign_in(client, who)
    assert client.get(f"{OPS}/reservations", headers=headers).status_code == 200


def test_the_website_shows_the_hotel_times_and_takes_an_arrival_time(client, admin_headers, staff_headers, db, room):
    assert client.get("/api/bookings/policy").json() == {"checkin_time": "14:00", "checkout_time": "12:00"}
    client.put(f"{OPS}/settings", headers=admin_headers, json={"checkin_time": "13:30"})
    assert client.get("/api/bookings/policy").json()["checkin_time"] == "13:30"

    booking_limiter.reset()
    check_in, check_out = stay(start_in_days=4)
    bad = client.post("/api/bookings", json={"room_id": room.id, "check_in": check_in, "check_out": check_out, "arrival_time": "7pm", **guest()})
    assert bad.status_code == 422
    made = client.post("/api/bookings", json={"room_id": room.id, "check_in": check_in, "check_out": check_out, "arrival_time": "19:30", **guest()})
    assert made.status_code == 201 and made.json()["arrival_time"] == "19:30"
    bid = booking_id(db, made.json()["reference"])
    assert client.get(f"{OPS}/bookings/{bid}", headers=staff_headers).json()["arrival_time"] == "19:30"
    # the guest's own booking is in its history, made by the guest on the website
    first = client.get(f"{OPS}/bookings/{bid}", headers=staff_headers).json()["history"][0]
    assert first["action"] == "booking.created" and first["role"] == "guest"


def test_a_late_check_out_agreed_with_the_guest(client, admin_headers, staff_headers, db, room):
    ids = units(client, admin_headers, room, ("101", 1))
    body = {"room_type_id": room.id, "unit_id": ids["101"], "check_in": day(0), "check_out": day(1), "first_name": "Hari",
            "phone": "9840012345", "arrival_time": "10:00", "departure_time": "15:00"}
    r = client.post(f"{OPS}/reservations", headers=staff_headers, json=body).json()
    assert (r["arrival_time"], r["departure_time"]) == ("10:00", "15:00")
    assert client.get(f"/api/admin/bookings/{r['id']}", headers=admin_headers).json()["departure_time"] == "15:00"

    # changed before the guest comes (and refused when it is not a time)
    ch = client.patch(f"{OPS}/bookings/{r['id']}", headers=staff_headers, json={"departure_time": "16:30"}).json()
    assert ch["departure_time"] == "16:30" and "leaving time 15:00 → 16:30" in ch["history"][-1]["summary"]
    assert client.patch(f"{OPS}/bookings/{r['id']}", headers=staff_headers, json={"departure_time": "4pm"}).status_code == 400

    # at check-in the room is held until that time on the last day
    st = client.post(f"{OPS}/bookings/{r['id']}/check-in", headers=staff_headers, json={"room_id": ids["101"]}).json()
    assert st["expected_checkout"] == f"{day(1)}T16:30:00"

    # in the house only the leaving time (and notes) change here, and the stay follows
    later = client.patch(f"{OPS}/bookings/{r['id']}", headers=staff_headers, json={"departure_time": "18:00"})
    assert later.status_code == 200, later.text
    assert later.json()["stay"]["expected_checkout"] == f"{day(1)}T18:00:00" and later.json()["stay"]["room_number"] == "101"
    assert client.patch(f"{OPS}/bookings/{r['id']}", headers=staff_headers, json={"guests": 2}).status_code == 400

    # the guest's bill at the front desk can set it too: back to the hotel's usual time
    back = client.patch(f"{OPS}/stays/{st['id']}", headers=staff_headers, json={"leave_time": ""})
    assert back.status_code == 200 and back.json()["expected_checkout"] == f"{day(1)}T12:00:00"
    db.expire_all()
    assert db.get(Booking, r["id"]).departure_time == ""
    assert client.patch(f"{OPS}/stays/{st['id']}", headers=staff_headers, json={"leave_time": "99:00"}).status_code == 400


def test_the_booking_page_shows_who_is_in_each_room_now_and_who_has_it_next(client, admin_headers, staff_headers, db, room):
    ids = units(client, admin_headers, room, ("101", 1), ("102", 2))
    client.post(f"{OPS}/stays", headers=staff_headers, json={"room_id": ids["101"], "guest_name": "Walk In", "nights": 1})
    dil = booking_id(db, web_booking(client, room, start=5, nights=2, first="Dil", email="dil@example.com")["reference"])
    client.post(f"{OPS}/bookings/{dil}/room", headers=staff_headers, json={"unit_id": ids["102"]})

    a = booking_id(db, web_booking(client, room, start=2, nights=2)["reference"])
    got = client.get(f"{OPS}/bookings/{a}/rooms", headers=staff_headers).json()
    assert (got["checkin_time"], got["checkout_time"]) == ("14:00", "12:00")
    opts = {r["number"]: r for r in got["rooms"]}
    # 101: a guest is in it now, but leaves before this guest comes, so it can still be chosen
    assert opts["101"]["free"] is True and opts["101"]["now"]["guest_name"] == "Walk In"
    assert opts["101"]["now"]["leaves_before"] is True and opts["101"]["now"]["expected_checkout"] == f"{day(1)}T12:00"
    # 102: nobody in it now; kept for Dil on later nights, which do not clash with these
    assert opts["102"]["now"] is None and opts["102"]["free"] is True
    assert [(x["guest_name"], x["clash"], x["departure_time"]) for x in opts["102"]["reserved"]] == [("Ms Dil Rao", False, "12:00")]

    # a guest on Dil's nights sees why 102 cannot be given
    b = booking_id(db, web_booking(client, room, start=5, nights=1, first="Ram", email="ram@example.com")["reference"])
    opts = {r["number"]: r for r in client.get(f"{OPS}/bookings/{b}/rooms", headers=staff_headers).json()["rooms"]}
    assert opts["102"]["free"] is False and opts["102"]["reserved"][0]["clash"] is True
    assert "reserved for Ms Dil Rao" in opts["102"]["reason"]
