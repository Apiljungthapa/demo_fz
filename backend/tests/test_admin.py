from datetime import timedelta
from pathlib import Path

from app.core.config import settings
from tests.conftest import bearer, ADMIN_EMAIL, ADMIN_PASSWORD, guest, keep_room, make_room, png_bytes, stay


def test_admin_routes_need_login(client):
    for path in ("/api/admin/rooms", "/api/admin/bookings", "/api/admin/dashboard/summary", "/api/admin/auth/me"):
        assert client.get(path).status_code == 401
    assert client.get("/api/admin/rooms", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_login_wrong_password(client, admin_headers):
    res = client.post("/api/admin/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong-password-1"})
    assert res.status_code == 401
    assert client.get("/api/admin/auth/me", headers=admin_headers).json()["email"] == ADMIN_EMAIL


def test_change_password_logs_out_old_tokens(client, admin_headers):
    import time

    time.sleep(1.1)  # token times are in whole seconds
    res = client.post("/api/admin/auth/change-password", headers=admin_headers,
                      json={"current_password": ADMIN_PASSWORD, "new_password": "a-new-password-99"})
    assert res.status_code == 200, res.text
    new_headers = bearer(client)
    assert client.get("/api/admin/auth/me", headers=admin_headers).status_code == 401
    assert client.get("/api/admin/auth/me", headers=new_headers).status_code == 200


def test_weak_new_password_refused(client, admin_headers):
    res = client.post("/api/admin/auth/change-password", headers=admin_headers,
                      json={"current_password": ADMIN_PASSWORD, "new_password": "short"})
    assert res.status_code == 422
    assert "new_password" in res.json()["errors"]


def test_room_crud(client, admin_headers):
    res = client.post("/api/admin/rooms", headers=admin_headers, json={
        "name": "Garden suite", "kind": "suite", "summary": "Opens onto the garden.", "price_per_night": 5200,
        "capacity": 3, "beds": "1 king bed", "amenities": ["Wi-Fi", "wi-fi", "Balcony"], "quantity": 2,
    })
    assert res.status_code == 201, res.text
    room = res.json()
    assert room["slug"] == "garden-suite"
    assert room["amenities"] == ["Wi-Fi", "Balcony"]

    dup = client.post("/api/admin/rooms", headers=admin_headers, json={"name": "garden suite", "price_per_night": 1, "capacity": 1})
    assert dup.status_code == 409

    res = client.patch(f"/api/admin/rooms/{room['id']}", headers=admin_headers, json={"price_per_night": 5500, "is_active": False})
    assert res.json()["price_per_night"] == 5500 and res.json()["is_active"] is False

    listing = client.get("/api/admin/rooms", headers=admin_headers, params={"state": "hidden", "q": "garden"}).json()
    assert listing["total"] == 1

    assert client.delete(f"/api/admin/rooms/{room['id']}", headers=admin_headers).status_code == 204
    assert client.get(f"/api/admin/rooms/{room['id']}", headers=admin_headers).status_code == 404


def test_room_with_bookings_cannot_be_deleted(client, admin_headers, room):
    check_in, check_out = stay()
    client.post("/api/bookings", json={"room_id": room.id, "check_in": check_in, "check_out": check_out, **guest()})
    res = client.delete(f"/api/admin/rooms/{room.id}", headers=admin_headers)
    assert res.status_code == 409
    assert "Hide it" in res.json()["detail"]


def test_room_photos(client, admin_headers, room):
    files = [("files", ("a.png", png_bytes(), "image/png")), ("files", ("b.png", png_bytes(color=(0, 0, 0)), "image/png"))]
    res = client.post(f"/api/admin/rooms/{room.id}/images", headers=admin_headers, files=files)
    assert res.status_code == 201, res.text
    images = res.json()
    assert len(images) == 2
    assert images[0]["url"].endswith(".webp") and images[0]["width"] == 1200

    served = client.get(images[0]["url"])
    assert served.status_code == 200 and served.headers["content-type"] == "image/webp"

    order = [images[1]["id"], images[0]["id"]]
    res = client.put(f"/api/admin/rooms/{room.id}/images/order", headers=admin_headers, json={"image_ids": order})
    assert [i["id"] for i in res.json()] == order
    public = client.get("/api/rooms/double-room").json()
    assert public["images"][0]["id"] == images[1]["id"]

    file_on_disk = settings.media_root / images[0]["url"].removeprefix(settings.media_url + "/")
    assert file_on_disk.exists()
    assert client.delete(f"/api/admin/rooms/{room.id}/images/{images[0]['id']}", headers=admin_headers).status_code == 204
    assert not Path(file_on_disk).exists()


def test_fake_image_refused(client, admin_headers, room):
    res = client.post(f"/api/admin/rooms/{room.id}/images", headers=admin_headers,
                      files=[("files", ("evil.png", b"<?php echo 1; ?>", "image/png"))])
    assert res.status_code == 422
    assert "not a photo" in res.json()["detail"]


def test_prices_and_seasonal_rates(client, admin_headers, db, room):
    other = make_room(db, name="Twin", slug="twin", price_per_night=2800)
    res = client.put("/api/admin/prices", headers=admin_headers,
                     json={"prices": [{"room_id": room.id, "price_per_night": 2600}, {"room_id": other.id, "price_per_night": 2900}]})
    assert res.status_code == 204
    assert client.get("/api/rooms/double-room").json()["price_per_night"] == 2600

    start = settings.today() + timedelta(days=20)
    rate = {"room_id": room.id, "name": "Holidays", "start_date": start.isoformat(),
            "end_date": (start + timedelta(days=5)).isoformat(), "price_per_night": 3500}
    res = client.post("/api/admin/rates", headers=admin_headers, json=rate)
    assert res.status_code == 201, res.text
    assert res.json()["room_name"] == "Double room"

    clash = dict(rate, name="Overlap", start_date=(start + timedelta(days=5)).isoformat(), end_date=(start + timedelta(days=8)).isoformat())
    assert client.post("/api/admin/rates", headers=admin_headers, json=clash).status_code == 409
    backwards = dict(rate, start_date=(start + timedelta(days=9)).isoformat())
    assert client.post("/api/admin/rates", headers=admin_headers, json=backwards).status_code == 422

    assert len(client.get("/api/admin/rates", headers=admin_headers).json()) == 1


def test_deleting_a_room_deletes_its_seasonal_prices(client, admin_headers, room):
    start = settings.today() + timedelta(days=20)
    rate = {"room_id": room.id, "name": "Holidays", "start_date": start.isoformat(),
            "end_date": (start + timedelta(days=5)).isoformat(), "price_per_night": 3500}
    assert client.post("/api/admin/rates", headers=admin_headers, json=rate).status_code == 201
    # Moving a seasonal price to another room updates the room name it reports.
    other = client.post("/api/admin/rooms", headers=admin_headers, json={
        "name": "Garden suite", "price_per_night": 5200, "capacity": 4, "quantity": 1,
    }).json()
    rate_id = client.get("/api/admin/rates", headers=admin_headers).json()[0]["id"]
    res = client.put(f"/api/admin/rates/{rate_id}", headers=admin_headers, json=dict(rate, room_id=other["id"]))
    assert res.status_code == 200, res.text
    assert res.json()["room_name"] == "Garden suite"

    assert client.delete(f"/api/admin/rooms/{other['id']}", headers=admin_headers).status_code == 204
    assert client.get("/api/admin/rates", headers=admin_headers).json() == []


def test_bookings_list_search_filter_sort(client, admin_headers, staff_headers, db):
    room = make_room(db, quantity=5)
    for i, (first, last, email) in enumerate([("Asha", "Rao", "asha@example.com"), ("Ben", "Khan", "ben@example.com"), ("Chen", "Li", "chen@example.com")]):
        check_in, check_out = stay(start_in_days=3 + i * 5, nights=1 + i)
        res = client.post("/api/bookings", json={"room_id": room.id, "check_in": check_in, "check_out": check_out,
                                                 **guest(first_name=first, last_name=last, email=email, phone=f"+91 90000 0000{i}")})
        assert res.status_code == 201

    page = client.get("/api/admin/bookings", headers=admin_headers).json()
    assert page["total"] == 3 and page["status_counts"]["pending"] == 3

    assert client.get("/api/admin/bookings", headers=admin_headers, params={"q": "khan"}).json()["total"] == 1
    assert client.get("/api/admin/bookings", headers=admin_headers, params={"q": "9000000002"}).json()["total"] == 1

    by_total = client.get("/api/admin/bookings", headers=admin_headers, params={"sort": "total_amount", "order": "desc"}).json()
    assert [b["last_name"] for b in by_total["items"]] == ["Li", "Khan", "Rao"]

    later = (settings.today() + timedelta(days=7)).isoformat()
    assert client.get("/api/admin/bookings", headers=admin_headers, params={"date_from": later}).json()["total"] == 2

    booking_id = by_total["items"][0]["id"]
    # confirming needs a room number kept for the guest
    refused = client.patch(f"/api/admin/bookings/{booking_id}", headers=staff_headers, json={"status": "confirmed"})
    assert refused.status_code == 409 and "room number" in refused.json()["detail"]
    keep_room(client, db, staff_headers, booking_id)
    res = client.patch(f"/api/admin/bookings/{booking_id}", headers=staff_headers, json={"status": "confirmed", "admin_notes": "Called guest"})
    assert res.json()["status"] == "confirmed" and res.json()["admin_notes"] == "Called guest"
    filtered = client.get("/api/admin/bookings", headers=admin_headers, params={"status": "confirmed"}).json()
    assert filtered["total"] == 1 and filtered["status_counts"]["pending"] == 2

    csv = client.get("/api/admin/bookings/export.csv", headers=admin_headers)
    assert csv.status_code == 200 and "Reference" in csv.text and csv.text.count("\n") == 4


def test_status_rules(client, admin_headers, staff_headers, room):
    check_in, check_out = stay()
    payload = {"room_id": room.id, "check_in": check_in, "check_out": check_out, **guest()}
    booking = client.post("/api/bookings", json=payload).json()
    detail = client.get("/api/admin/bookings", headers=admin_headers).json()["items"][0]
    assert detail["allowed_statuses"] == ["confirmed", "cancelled"]

    url = f"/api/admin/bookings/{detail['id']}"
    assert client.patch(url, headers=staff_headers, json={"status": "checked_out"}).status_code == 409
    assert client.patch(url, headers=staff_headers, json={"status": "checked_in"}).status_code == 409  # check-in is done on the Rooms screen
    assert client.patch(url, headers=staff_headers, json={"status": "cancelled"}).status_code == 200

    # Someone else takes the room; the cancelled booking cannot come back.
    assert client.post("/api/bookings", json=payload).status_code == 201
    res = client.patch(url, headers=staff_headers, json={"status": "pending"})
    assert res.status_code == 409, booking


def test_dashboard(client, admin_headers, db):
    room = make_room(db, quantity=2)
    today = settings.today()
    res = client.post("/api/bookings", json={"room_id": room.id, "check_in": today.isoformat(),
                                             "check_out": (today + timedelta(days=3)).isoformat(), **guest()})
    assert res.status_code == 201

    summary = client.get("/api/admin/dashboard/summary", headers=admin_headers).json()
    assert summary["arrivals_today"] == 1
    assert summary["pending"] == 1
    assert summary["bookings_this_month"] == 1
    assert summary["rooms_total"] == 2
    assert summary["occupancy_next_30"] == round(3 * 50 / 30, 1)
    assert len(summary["recent_bookings"]) == 1

    for range_key, points in (("30d", 30), ("12m", 12)):
        charts = client.get("/api/admin/dashboard/charts", headers=admin_headers, params={"range": range_key}).json()
        assert len(charts["bookings_over_time"]) == points
        assert sum(p["value"] for p in charts["bookings_over_time"]) == 1
        assert charts["by_room"][0]["value"] == 1
        assert {s["key"] for s in charts["by_status"]} == {"pending", "confirmed", "checked_in", "checked_out", "cancelled", "no_show"}
        assert len(charts["occupancy_next_30"]) == 30
        assert charts["occupancy_next_30"][0]["value"] == 50


def test_gallery(client, admin_headers, room):
    res = client.post("/api/admin/gallery", headers=admin_headers,
                      files=[("files", ("front.png", png_bytes(), "image/png"))], data={"category": "restaurant", "caption": "Dining room"})
    assert res.status_code == 201, res.text
    photo = res.json()[0]
    client.post(f"/api/admin/rooms/{room.id}/images", headers=admin_headers, files=[("files", ("r.png", png_bytes(), "image/png"))])

    public = client.get("/api/gallery").json()
    assert [p["category"] for p in public] == ["restaurant", "rooms"]
    assert public[1]["room_slug"] == "double-room"
    assert len(client.get("/api/gallery", params={"category": "restaurant"}).json()) == 1

    res = client.patch(f"/api/admin/gallery/{photo['id']}", headers=admin_headers, json={"caption": "Front", "category": "hotel"})
    assert res.json()["category"] == "hotel"
    assert client.delete(f"/api/admin/gallery/{photo['id']}", headers=admin_headers).status_code == 204
    assert len(client.get("/api/gallery").json()) == 1
