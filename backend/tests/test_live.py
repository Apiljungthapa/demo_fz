"""Live updates over a WebSocket: a new website booking reaches the people who look after rooms straight away,
every screen hears that something changed, and nobody without a login (or from another website) can listen."""
import asyncio

import pytest
from starlette.websockets import WebSocketDisconnect

from app.services.live import hub, publish, topics_for
from tests.conftest import keep_room
from tests.test_alerts import book
from tests.test_permissions import add, sign_in

LIVE = "/api/admin/live"


@pytest.fixture(autouse=True)
def quick_hub(monkeypatch):
    monkeypatch.setattr(hub, "poll_seconds", 0.3)


def next_of(ws, kind, limit=10, topic=None):
    """The next message of this type (about this topic, if given). Other messages may come first."""
    for _ in range(limit):
        msg = ws.receive_json()
        if msg["type"] == kind and (topic is None or topic in msg.get("topics", ())):
            return msg
    raise AssertionError(f"no {kind} message")


def test_a_new_website_booking_is_pushed_to_room_staff_at_once(client, admin_headers, room, db):
    add(client, admin_headers, "waiter")
    waiter = sign_in(client, "waiter")
    with client.websocket_connect(LIVE, headers=admin_headers) as owner_ws, client.websocket_connect(LIVE, headers=waiter) as waiter_ws:
        assert owner_ws.receive_json() == {"type": "hello", "booking_alerts": True}
        assert waiter_ws.receive_json() == {"type": "hello", "booking_alerts": False}
        owner_ws.send_text("ping")
        assert owner_ws.receive_json() == {"type": "pong"}

        booked = book(client, room)
        assert next_of(owner_ws, "booking.new") == {"type": "booking.new"}
        page = client.get("/api/admin/bookings", headers=admin_headers).json()["items"]
        assert page[0]["reference"] == booked["reference"]
        assert "bookings" in next_of(owner_ws, "changed")["topics"]
        # a waiter is not told who booked, only that something changed (their screens refresh what they may see)
        first = waiter_ws.receive_json()
        assert first["type"] == "changed" and "bookings" in first["topics"]

        # a change made at the front desk reaches the open screens too
        keep_room(client, db, admin_headers, page[0]["id"])
        assert "rooms" in next_of(owner_ws, "changed")["topics"]
        client.patch(f"/api/admin/bookings/{page[0]['id']}", headers=admin_headers, json={"status": "confirmed"})
        assert "rooms" in next_of(owner_ws, "changed")["topics"]

        # ...and so does a change in the restaurant, with its own topic (a new table shows on every waiter's screen)
        assert client.post("/api/admin/pos/tables", headers=admin_headers, json={"name": "T-Live", "seats": 4}).status_code < 400
        assert next_of(waiter_ws, "changed", topic="pos")


def test_a_change_made_in_another_server_process_arrives_too(client, admin_headers):
    """Production runs several worker processes: a change saved by another one is found in the live_events table."""
    with client.websocket_connect(LIVE, headers=admin_headers) as ws:
        assert ws.receive_json()["type"] == "hello"
        hub.poke = lambda: None  # as if the change happened in another process: nobody wakes this one up
        try:
            asyncio.run(publish(("stock",)))
            assert next_of(ws, "changed")["topics"] == ["stock"]
        finally:
            del hub.poke


def test_which_screens_a_change_touches():
    assert topics_for("GET", "/api/admin/pos/orders") == ()  # reading changes nothing
    assert topics_for("POST", "/api/admin/auth/login") == ()
    assert topics_for("POST", "/api/bookings") == ("bookings", "rooms", "booking.new")  # a guest booked on the website
    assert "booking.new" not in topics_for("POST", "/api/admin/pos/reservations")  # the desk typed it in: no pop-up
    assert topics_for("POST", "/api/admin/pos/orders/5/items") == ("pos",)
    assert set(topics_for("POST", "/api/admin/pos/orders/5/charge-room")) == {"pos", "stock", "rooms"}
    assert topics_for("PUT", "/api/admin/pos/inventory/3") == ("stock",)
    assert "payroll" in topics_for("POST", "/api/admin/pos/payroll/attendance")
    assert "prices" in topics_for("PUT", "/api/admin/rates/2")
    assert topics_for("POST", "/api/admin/something-new") == ("*",)  # not listed yet: every screen looks again


def test_the_socket_needs_a_login_and_our_own_website(client, admin_headers):
    with client.websocket_connect(LIVE) as ws:  # no login: opened, then closed with "log in again"
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4401
    with client.websocket_connect(LIVE, headers={"Authorization": "Bearer not-a-token"}) as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4401
    # another website cannot open it with this browser's login
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(LIVE, headers={**admin_headers, "Origin": "https://evil.example"}) as ws:
            ws.receive_json()
    # our own page can
    with client.websocket_connect(LIVE, headers={**admin_headers, "Origin": "http://localhost:5173"}) as ws:
        assert ws.receive_json()["type"] == "hello"
