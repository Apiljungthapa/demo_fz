from datetime import timedelta
from decimal import Decimal

from app.core.config import settings
from app.models import Booking, SeasonalRate
from tests.conftest import guest, make_room, stay


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_security_headers(client):
    res = client.get("/api/health")
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"


def test_lists_only_active_rooms(client, db, room):
    make_room(db, name="Old room", slug="old-room", is_active=False)
    rooms = client.get("/api/rooms").json()
    assert [r["name"] for r in rooms] == ["Double room"]
    assert rooms[0]["price_per_night"] == 2500
    assert rooms[0]["availability"] is None


def test_room_filters_and_sort(client, db):
    make_room(db, name="Single", slug="single", capacity=1, price_per_night=Decimal("1800"))
    make_room(db, name="Family", slug="family", capacity=3, price_per_night=Decimal("4200"))
    make_room(db, name="Twin", slug="twin", capacity=2, price_per_night=Decimal("2800"))

    names = [r["name"] for r in client.get("/api/rooms", params={"sort": "price_desc"}).json()]
    assert names == ["Family", "Twin", "Single"]
    names = [r["name"] for r in client.get("/api/rooms", params={"guests": 2, "sort": "price_asc"}).json()]
    assert names == ["Twin", "Family"]
    names = [r["name"] for r in client.get("/api/rooms", params={"max_price": 3000}).json()]
    assert set(names) == {"Single", "Twin"}


def test_room_detail_by_slug(client, room):
    assert client.get("/api/rooms/double-room").json()["id"] == room.id
    assert client.get("/api/rooms/nope").status_code == 404


def test_availability_on_list(client, room):
    check_in, check_out = stay(nights=3)
    data = client.get("/api/rooms", params={"check_in": check_in, "check_out": check_out}).json()
    assert data[0]["availability"]["available"] is True
    assert data[0]["availability"]["nights"] == 3
    assert data[0]["availability"]["total_price"] == 7500


def test_quote_uses_seasonal_price(client, db, room):
    check_in, check_out = stay(start_in_days=10, nights=3)
    first = settings.today() + timedelta(days=10)
    db.add(SeasonalRate(room_id=room.id, name="Festival", start_date=first + timedelta(days=1),
                        end_date=first + timedelta(days=1), price_per_night=Decimal("4000")))
    db.commit()
    q = client.get(f"/api/rooms/{room.id}/quote", params={"check_in": check_in, "check_out": check_out, "guests": 2}).json()
    assert [n["price"] for n in q["nightly"]] == [2500, 4000, 2500]
    assert [n["offer"] for n in q["nightly"]] == [None, "Festival", None]
    assert q["total"] == 9000
    assert q["available"] is True


def test_website_shows_the_seasonal_price_for_the_dates_of_the_offer(client, db, room):
    first = settings.today() + timedelta(days=10)
    db.add(SeasonalRate(room_id=room.id, name="Dashain", start_date=first, end_date=first + timedelta(days=4), price_per_night=Decimal("1800")))
    db.commit()

    # no dates: the room announces the offer and its dates
    [listed] = client.get("/api/rooms").json()
    assert listed["price_per_night"] == 2500
    assert [(o["name"], o["price_per_night"], o["start_date"]) for o in listed["offers"]] == [("Dashain", 1800, first.isoformat())]
    assert client.get(f"/api/rooms/{room.slug}").json()["offers"][0]["name"] == "Dashain"

    # the dates of the offer: the price for the stay is the offer price
    inside = client.get("/api/rooms", params={"check_in": first.isoformat(), "check_out": (first + timedelta(days=3)).isoformat()}).json()[0]["availability"]
    assert inside["average_per_night"] == 1800 and inside["total_price"] == 5400
    assert inside["offers"] == ["Dashain"] and inside["regular_total"] == 7500

    # other dates: the usual price, and no offer named
    outside = client.get("/api/rooms", params={"check_in": (first + timedelta(days=20)).isoformat(), "check_out": (first + timedelta(days=22)).isoformat()}).json()[0]["availability"]
    assert outside["average_per_night"] == 2500 and outside["offers"] == []

    # one that is far away is not announced yet
    db.add(SeasonalRate(room_id=room.id, name="Far away", start_date=settings.today() + timedelta(days=200), end_date=settings.today() + timedelta(days=205), price_per_night=Decimal("900")))
    db.commit()
    assert [o["name"] for o in client.get("/api/rooms").json()[0]["offers"]] == ["Dashain"]

    # an offer that is over is not announced
    db.add(SeasonalRate(room_id=room.id, name="Old", start_date=settings.today() - timedelta(days=9), end_date=settings.today() - timedelta(days=5), price_per_night=Decimal("100")))
    db.commit()
    assert [o["name"] for o in client.get("/api/rooms").json()[0]["offers"]] == ["Dashain"]


def test_quote_explains_bad_dates(client, room):
    past = (settings.today() - timedelta(days=1)).isoformat()
    q = client.get(f"/api/rooms/{room.id}/quote", params={"check_in": past, "check_out": settings.today().isoformat()}).json()
    assert q["available"] is False
    assert "past" in q["message"]


def test_quote_too_many_guests(client, room):
    check_in, check_out = stay()
    q = client.get(f"/api/rooms/{room.id}/quote", params={"check_in": check_in, "check_out": check_out, "guests": 3}).json()
    assert q["available"] is False
    assert "sleeps up to 2" in q["message"]


def test_book_a_room(client, db, room):
    check_in, check_out = stay(nights=2)
    res = client.post("/api/bookings", json={"room_id": room.id, "check_in": check_in, "check_out": check_out, **guest()})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["reference"].startswith("FP") and len(body["reference"]) == 8
    assert body["status"] == "pending"
    assert body["total_amount"] == 5000
    assert body["room"]["name"] == "Double room"
    assert len(body["price_breakdown"]) == 2

    found = client.get("/api/bookings/lookup", params={"reference": body["reference"].lower(), "email": "ASHA@example.com"})
    assert found.status_code == 200
    wrong = client.get("/api/bookings/lookup", params={"reference": body["reference"], "email": "other@example.com"})
    assert wrong.status_code == 404


def test_last_room_cannot_be_booked_twice(client, room):
    check_in, check_out = stay(nights=3)
    payload = {"room_id": room.id, "check_in": check_in, "check_out": check_out, **guest()}
    assert client.post("/api/bookings", json=payload).status_code == 201
    second = client.post("/api/bookings", json=payload)
    assert second.status_code == 409
    assert "fully booked" in second.json()["detail"]


def test_a_sold_out_room_says_from_which_date_it_is_free_again(client, db, room, monkeypatch):
    """The only double room is taken on the nights of day 10, 11 and 13. Two nights from day 11: day 11 is full, and
    the first two free nights in a row start on day 14 (day 12 is free but day 13 is not)."""
    day = lambda n: settings.today() + timedelta(days=n)  # noqa: E731
    for a, b in ((10, 12), (13, 14)):
        res = client.post("/api/bookings", json={"room_id": room.id, "check_in": day(a).isoformat(), "check_out": day(b).isoformat(), **guest()})
        assert res.status_code == 201, res.text
    asked = {"check_in": day(11).isoformat(), "check_out": day(13).isoformat()}

    q = client.get(f"/api/rooms/{room.id}/quote", params={**asked, "guests": 2}).json()
    assert q["available"] is False
    assert q["full_nights"] == [day(11).isoformat()]
    assert (q["next_check_in"], q["next_check_out"]) == (day(14).isoformat(), day(16).isoformat())
    assert "free again from" in q["message"] and f"{day(14).day} {day(14).strftime('%b')}" in q["message"]

    # the room list says the same for the dates searched
    a = client.get("/api/rooms", params=asked).json()[0]["availability"]
    assert a["available"] is False and a["full_nights"] == [day(11).isoformat()]
    assert (a["next_check_in"], a["next_check_out"]) == (day(14).isoformat(), day(16).isoformat())

    # someone trying to book anyway is told the same
    late = client.post("/api/bookings", json={"room_id": room.id, **asked, **guest()})
    assert late.status_code == 409 and "free again from" in late.json()["detail"]

    # and the dates offered really are free
    assert client.get(f"/api/rooms/{room.id}/quote", params={"check_in": q["next_check_in"], "check_out": q["next_check_out"]}).json()["available"] is True

    # a free stay names no full nights
    free = client.get(f"/api/rooms/{room.id}/quote", params={"check_in": day(20).isoformat(), "check_out": day(22).isoformat()}).json()
    assert free["full_nights"] == [] and free["next_check_in"] is None

    # nothing free soon enough: the guest is told to try other dates
    monkeypatch.setattr("app.services.stay.LOOK_AHEAD_DAYS", 2)
    none = client.get(f"/api/rooms/{room.id}/quote", params={"check_in": day(10).isoformat(), "check_out": day(12).isoformat()}).json()
    assert none["full_nights"] == [day(10).isoformat(), day(11).isoformat()]
    assert none["next_check_in"] is None and "Try other dates" in none["message"]


def test_quantity_counts_per_night(client, db):
    """Two rooms of a kind: bookings on different nights leave one room free for a longer stay."""
    room = make_room(db, quantity=2)
    base = settings.today() + timedelta(days=5)
    for offset in (0, 2):
        res = client.post("/api/bookings", json={
            "room_id": room.id, "check_in": (base + timedelta(days=offset)).isoformat(),
            "check_out": (base + timedelta(days=offset + 1)).isoformat(), **guest(),
        })
        assert res.status_code == 201
    long_stay = {"room_id": room.id, "check_in": base.isoformat(), "check_out": (base + timedelta(days=3)).isoformat(), **guest()}
    assert client.post("/api/bookings", json=long_stay).status_code == 201
    assert client.post("/api/bookings", json=long_stay).status_code == 409


def test_cancelled_booking_frees_the_room(client, db, room):
    check_in, check_out = stay()
    payload = {"room_id": room.id, "check_in": check_in, "check_out": check_out, **guest()}
    ref = client.post("/api/bookings", json=payload).json()["reference"]
    booking = db.query(Booking).filter_by(reference=ref).one()
    booking.status = "cancelled"
    db.commit()
    assert client.post("/api/bookings", json=payload).status_code == 201


def test_booking_validation_messages(client, room):
    check_in, check_out = stay()
    res = client.post("/api/bookings", json={
        "room_id": room.id, "check_in": check_in, "check_out": check_out,
        **guest(email="not-an-email", phone="12", title="King"),
    })
    assert res.status_code == 422
    errors = res.json()["errors"]
    assert {"email", "phone", "title"} <= set(errors)
    # Messages are plain sentences a guest can act on, not validator jargon.
    assert errors["email"] == "Enter an email address like name@example.com."
    assert errors["title"] == "Choose one of the options."


def test_missing_name_says_required(client, room):
    check_in, check_out = stay()
    res = client.post("/api/bookings", json={"room_id": room.id, "check_in": check_in, "check_out": check_out, **guest(first_name="  ")})
    assert res.status_code == 422
    assert res.json()["errors"]["first_name"] == "This is required."


def test_booking_rules(client, room):
    past_in = (settings.today() - timedelta(days=2)).isoformat()
    past_out = (settings.today() - timedelta(days=1)).isoformat()
    res = client.post("/api/bookings", json={"room_id": room.id, "check_in": past_in, "check_out": past_out, **guest()})
    assert res.status_code == 422 and "past" in res.json()["detail"]

    check_in, check_out = stay(nights=40)
    res = client.post("/api/bookings", json={"room_id": room.id, "check_in": check_in, "check_out": check_out, **guest()})
    assert res.status_code == 422 and "at most" in res.json()["detail"]

    check_in, check_out = stay()
    res = client.post("/api/bookings", json={"room_id": room.id, "check_in": check_in, "check_out": check_out, **guest(guests=5)})
    assert res.status_code == 422 and "sleeps up to" in res.json()["detail"]


def test_honeypot_blocks_bots(client, room):
    check_in, check_out = stay()
    res = client.post("/api/bookings", json={
        "room_id": room.id, "check_in": check_in, "check_out": check_out, **guest(), "website": "http://spam",
    })
    assert res.status_code == 400


def test_hidden_room_cannot_be_booked(client, db):
    hidden = make_room(db, is_active=False)
    check_in, check_out = stay()
    res = client.post("/api/bookings", json={"room_id": hidden.id, "check_in": check_in, "check_out": check_out, **guest()})
    assert res.status_code == 404


def test_booking_rate_limit(client, db):
    room = make_room(db, quantity=50)
    for i in range(10):
        check_in, check_out = stay(start_in_days=3 + i)
        assert client.post("/api/bookings", json={"room_id": room.id, "check_in": check_in, "check_out": check_out, **guest()}).status_code == 201
    check_in, check_out = stay(start_in_days=30)
    res = client.post("/api/bookings", json={"room_id": room.id, "check_in": check_in, "check_out": check_out, **guest()})
    assert res.status_code == 429
