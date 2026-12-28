"""The public website's booking form and lookup: bad input, sold-out rooms, repeated submissions, guessing."""
from datetime import timedelta

from app.core.config import settings
from app.core.ratelimit import booking_limiter
from tests.conftest import guest, stay


def book(client, room, **over):
    check_in, check_out = stay()
    body = {"room_id": room.id, "check_in": check_in, "check_out": check_out, **guest(), **over}
    return client.post("/api/bookings", json=body)


def test_the_booking_form_refuses_bad_input(client, room):
    ok = book(client, room)
    assert ok.status_code == 201, ok.text
    cases = {
        "no guests": {"guests": 0},
        "too many guests for the form": {"guests": 21},
        "more than the room sleeps": {"guests": 3},
        "no name": {"first_name": "  "},
        "bad email": {"email": "not-an-email"},
        "bad phone": {"phone": "abc"},
        "short phone": {"phone": "12345"},
        "unknown title": {"title": "Lord"},
        "huge request text": {"special_requests": "x" * 1001},
        "bot filled the hidden field": {"website": "http://spam.example"},
        "unknown room": {"room_id": 9999},
        "check-out before check-in": {"check_in": stay()[1], "check_out": stay()[0]},
        "same-day stay": {"check_out": stay()[0]},
        "in the past": {"check_in": (settings.today() - timedelta(days=1)).isoformat()},
        "far too long": {"check_out": (settings.today() + timedelta(days=3 + 400)).isoformat()},
    }
    for name, over in cases.items():
        booking_limiter.reset()  # ten tries an hour is the real limit; this test is about the answers
        res = book(client, room, email=f"{abs(hash(name))}@example.com", **over) if "email" not in over else book(client, room, **over)
        assert res.status_code in (400, 404, 422), (name, res.status_code, res.text)


def test_html_in_a_name_is_stored_as_plain_text_and_never_run(client, room):
    res = book(client, room, first_name="<script>alert(1)</script>", special_requests="<img src=x onerror=alert(1)>")
    assert res.status_code == 201
    assert res.json()["first_name"] == "<script>alert(1)</script>"  # kept as text; React shows it escaped
    assert res.headers["content-type"].startswith("application/json")


def test_the_last_room_cannot_be_booked_twice(client, room):
    assert room.quantity == 1
    assert book(client, room).status_code == 201
    second = book(client, room, email="other@example.com")
    assert second.status_code == 409


def test_booking_lookup_needs_the_right_email_and_is_rate_limited(client, room):
    ref = book(client, room).json()["reference"]
    assert client.get("/api/bookings/lookup", params={"reference": ref, "email": "wrong@example.com"}).status_code == 404
    assert client.get("/api/bookings/lookup", params={"reference": ref, "email": "ASHA@example.com"}).status_code == 200
    codes = [client.get("/api/bookings/lookup", params={"reference": "FPAAAAAA", "email": "x@example.com"}).status_code for _ in range(25)]
    assert 429 in codes and codes[0] == 404


def test_the_spreadsheet_does_not_run_what_a_guest_typed(client, admin_headers, staff_headers, room):
    res = book(client, room, first_name="=HYPERLINK(\"http://evil.example\",\"click\")", special_requests="@SUM(1+1)")
    assert res.status_code == 201, res.text
    csv_text = client.get("/api/admin/bookings/export.csv", headers=staff_headers).text
    assert "'=HYPERLINK" in csv_text and ",=HYPERLINK" not in csv_text and "'@SUM" in csv_text
