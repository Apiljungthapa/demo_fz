"""When a guest books on the website, everyone who looks after rooms is told - and nobody else."""
from app.core.ratelimit import booking_limiter
from tests.conftest import bearer, guest, stay
from tests.test_permissions import PASSWORD, STAFF, add, sign_in

ALERTS = "/api/admin/alerts/bookings"


def book(client, room, first="Asha", email="asha@example.com", start=3, **kw):
    booking_limiter.reset()
    check_in, check_out = stay(start_in_days=start)
    res = client.post("/api/bookings", json={"room_id": room.id, "check_in": check_in, "check_out": check_out, **guest(first_name=first, email=email, **kw)})
    assert res.status_code == 201, res.text
    return res.json()


def test_new_website_bookings_reach_everyone_with_room_access(client, admin_headers, room):
    for kind in ("reception", "manager", "waiter", "store"):
        add(client, admin_headers, kind)
    # a person with only "Rooms" ticked (nothing else) is told too
    client.post(STAFF, headers=admin_headers, json={"email": "roomsonly@example.com", "full_name": "Rooms Only", "password": PASSWORD,
                                                    "user_type": "waiter", "permissions": ["rooms", "account"]})
    heads = {k: sign_in(client, k) for k in ("reception", "manager", "waiter", "store")}
    client.post("/api/admin/auth/login", json={"email": "roomsonly@example.com", "password": PASSWORD, "portal": "staff"})
    heads["roomsonly"] = bearer(client)
    heads["owner"] = admin_headers

    # nothing yet: a screen that has just opened learns the state without being told about old bookings
    base = client.get(ALERTS, headers=heads["reception"]).json()
    assert base == {"pending": 0, "latest_id": 0, "new": [], "new_count": 0}

    first = book(client, room, "Asha")
    seen_before = 0
    for who in ("reception", "manager", "owner", "roomsonly"):  # every person with room access sees it
        got = client.get(ALERTS, headers=heads[who], params={"after_id": seen_before}).json()
        assert got["pending"] == 1 and got["new_count"] == 1 and got["new"][0]["reference"] == first["reference"], who
        assert got["new"][0]["guest_name"] == "Ms Asha Rao" and got["new"][0]["room_name"] == room.name
    for who in ("waiter", "store"):  # people without room access are not
        assert client.get(ALERTS, headers=heads[who]).status_code == 403, who
    assert client.get(ALERTS).status_code == 401  # and the public is not

    # a screen that has seen the first booking is only told about the next one
    latest = client.get(ALERTS, headers=heads["reception"]).json()["latest_id"]
    again = client.get(ALERTS, headers=heads["reception"], params={"after_id": latest}).json()
    assert again["new"] == [] and again["new_count"] == 0
    second = book(client, room, "Dil", email="dil@example.com", start=20)
    news = client.get(ALERTS, headers=heads["reception"], params={"after_id": latest}).json()
    assert [n["reference"] for n in news["new"]] == [second["reference"]] and news["pending"] == 2


def test_rejecting_a_booking_lowers_the_waiting_count_but_not_the_latest(client, admin_headers, room):
    booked = book(client, room)
    page = client.get("/api/admin/bookings", headers=admin_headers).json()
    client.patch(f"/api/admin/bookings/{page['items'][0]['id']}", headers=admin_headers, json={"status": "cancelled"})
    state = client.get(ALERTS, headers=admin_headers).json()
    assert state["pending"] == 0 and state["latest_id"] == page["items"][0]["id"] and booked["reference"]
