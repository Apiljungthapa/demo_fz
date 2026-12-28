import pytest
from sqlalchemy import func, select

from app.models.audit import AuditLog
from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD, STAFF_EMAIL, STAFF_PASSWORD, bearer, guest, keep_room, stay


def cookie_login(client):
    res = client.post("/api/admin/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert res.status_code == 200, res.text
    return res


@pytest.fixture
def owner(client, db, admin_headers):
    return admin_headers


# ---------- the login cookie

def test_login_uses_a_protected_cookie_and_returns_no_token(client, owner):
    res = cookie_login(client)
    assert "access_token" not in res.json() and res.json()["admin"]["role"] == "admin"
    cookies = [h.lower() for h in res.headers.get_list("set-cookie")]
    session = next(c for c in cookies if c.startswith("forthpos_session_admin="))
    assert "httponly" in session and "samesite=strict" in session and "path=/api" in session
    csrf = next(c for c in cookies if c.startswith("forthpos_csrf_admin="))
    assert "httponly" not in csrf and "samesite=strict" in csrf  # the page must be able to read this one


def test_cookie_login_needs_the_csrf_value_for_changes(client, owner):
    cookie_login(client)
    assert client.get("/api/admin/auth/me").status_code == 200  # reading needs no extra value
    body = {"title": "Lunch"}
    assert client.post("/api/admin/menu/categories", json=body).status_code == 403  # no CSRF header
    assert client.post("/api/admin/menu/categories", json=body, headers={"X-CSRF-Token": "guess"}).status_code == 403

    csrf = client.cookies.get("forthpos_csrf_admin")
    # Even with the right value, a request that says it came from another website is refused
    assert client.post("/api/admin/menu/categories", json=body, headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example"}).status_code == 403
    ok = client.post("/api/admin/menu/categories", json=body, headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5173"})
    assert ok.status_code == 201, ok.text
    # The panel also works from the address it was served on (127.0.0.1, a LAN address, another port)...
    here = client.post("/api/admin/menu/categories", json={"title": "Dinner"}, headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"})
    assert here.status_code == 201, here.text
    # ...but a look-alike address is still another website
    assert client.post("/api/admin/menu/categories", json=body, headers={"X-CSRF-Token": csrf, "Origin": "http://testserver.evil.example"}).status_code == 403


def test_logout_ends_the_cookie_login(client, owner):
    cookie_login(client)
    assert client.get("/api/admin/auth/me").status_code == 200
    assert client.post("/api/admin/auth/logout").status_code == 204
    assert client.get("/api/admin/auth/me").status_code == 401


def test_a_forged_cookie_is_refused(client):
    client.cookies.set("forthpos_session_admin", "not-a-real-token", path="/api")
    assert client.get("/api/admin/auth/me").status_code == 401


# ---------- the audit log

def test_changes_are_written_to_the_audit_log(client, owner, staff_headers, room, db):
    check_in, check_out = stay()
    client.post("/api/bookings", json=guest(room_id=room.id, check_in=check_in, check_out=check_out))
    booking_id = client.get("/api/admin/bookings", headers=owner).json()["items"][0]["id"]
    keep_room(client, db, staff_headers, booking_id)
    client.patch(f"/api/admin/bookings/{booking_id}", headers=staff_headers, json={"status": "confirmed"})
    client.post(f"/api/admin/bookings/{booking_id}/payment", headers=staff_headers, json={"paid": True})
    client.post("/api/admin/staff", headers=owner, json={"email": "cook@example.com", "full_name": "Desk", "password": "front-desk-2026"})
    client.patch(f"/api/admin/rooms/{room.id}", headers=owner, json={"name": "Renamed room"})

    log = client.get("/api/admin/audit", headers=owner).json()
    by_action = {i["action"]: i for i in log["items"]}
    assert {"booking.created", "booking.update", "booking.payment", "staff.create", "room.update", "auth.login"} <= set(by_action)

    update = by_action["booking.update"]
    assert update["actor_email"] == STAFF_EMAIL and update["actor_role"] == "staff"  # the front desk approves bookings
    assert "to confirmed" in update["summary"] and update["details"] == {"status": "confirmed"}
    assert "as paid" in by_action["booking.payment"]["summary"]
    assert by_action["booking.created"]["actor_role"] == "guest"
    # The password a staff account was given is never stored in the log
    assert by_action["staff.create"]["details"]["password"] == "(hidden)"
    assert "front-desk-2026" not in str(log)
    # Newest first
    assert [i["id"] for i in log["items"]] == sorted((i["id"] for i in log["items"]), reverse=True)


def test_failed_logins_and_failed_actions(client, owner, staff_headers, db):
    assert client.post("/api/admin/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong-password-1"}).status_code == 401
    # A request that is refused changes nothing, so it is not logged as a change
    before = db.scalar(select(func.count()).select_from(AuditLog))
    assert client.patch("/api/admin/bookings/99999", headers=staff_headers, json={"status": "confirmed"}).status_code == 404
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(AuditLog)) == before

    items = client.get("/api/admin/audit", headers=owner, params={"kind": "auth"}).json()["items"]
    failed = next(i for i in items if i["action"] == "auth.login_failed")
    assert failed["actor_email"] == ADMIN_EMAIL and failed["actor_role"] == "guest"
    assert "wrong-password-1" not in str(items)


def test_filters_and_who_can_read_the_log(client, owner, room):
    client.patch(f"/api/admin/rooms/{room.id}", headers=owner, json={"name": "Garden suite"})
    only_rooms = client.get("/api/admin/audit", headers=owner, params={"kind": "room"}).json()
    assert only_rooms["total"] == 1
    assert "Double room" in only_rooms["items"][0]["summary"]  # named as it was before the change
    assert only_rooms["items"][0]["details"] == {"name": "Garden suite"}
    assert client.get("/api/admin/audit", headers=owner, params={"q": "nothing-matches-this"}).json()["total"] == 0

    # Staff cannot read it, and it cannot be wiped
    client.post("/api/admin/staff", headers=owner, json={"email": "s@example.com", "full_name": "S", "password": "front-desk-2026"})
    assert client.post("/api/admin/auth/login", json={"email": "s@example.com", "password": "front-desk-2026", "portal": "staff"}).status_code == 200
    staff = bearer(client)
    assert client.get("/api/admin/audit", headers=staff).status_code == 403
    assert client.delete("/api/admin/audit", headers=owner).status_code == 405
    assert client.get("/api/admin/audit").status_code == 401


def test_owner_and_front_desk_can_be_logged_in_together_in_one_browser(client, admin_headers, staff_headers):
    # One browser, two logins (for example two tabs). Each page says which role it is acting as.
    own = client.post("/api/admin/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD, "portal": "admin"})
    assert own.status_code == 200
    desk = client.post("/api/admin/auth/login", json={"email": STAFF_EMAIL, "password": STAFF_PASSWORD, "portal": "staff"})
    assert desk.status_code == 200
    assert client.cookies.get("forthpos_session_admin") and client.cookies.get("forthpos_session_staff")
    as_owner = {"X-Portal": "admin", "X-CSRF-Token": client.cookies.get("forthpos_csrf_admin")}
    as_desk = {"X-Portal": "staff", "X-CSRF-Token": client.cookies.get("forthpos_csrf_staff")}
    assert client.get("/api/admin/auth/me", headers=as_owner).json()["role"] == "admin"
    assert client.get("/api/admin/auth/me", headers=as_desk).json()["role"] == "staff"
    # the owner's page can still add a room after the front desk logged in
    made = client.post("/api/admin/rooms", headers=as_owner, json={"name": "Together room", "price_per_night": 3000, "capacity": 2, "quantity": 1})
    assert made.status_code == 201, made.text
    # and each role keeps its own limits
    assert client.post("/api/admin/rooms", headers=as_desk, json={"name": "No", "price_per_night": 1, "capacity": 1, "quantity": 1}).status_code == 403
    # logging out of one leaves the other
    assert client.post("/api/admin/auth/logout", headers=as_desk).status_code == 204
    assert client.get("/api/admin/auth/me", headers=as_desk).status_code == 401
    assert client.get("/api/admin/auth/me", headers=as_owner).status_code == 200


def test_only_failed_logins_count_towards_the_limit(client, admin_headers):
    good = {"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD, "portal": "admin"}
    bad = {**good, "password": "wrong-password-1"}
    for _ in range(12):
        assert client.post("/api/admin/auth/login", json=good).status_code == 200
    for _ in range(10):
        assert client.post("/api/admin/auth/login", json=bad).status_code == 401
    assert client.post("/api/admin/auth/login", json=bad).status_code == 429


def test_only_the_owner_removes_booking_entries_and_a_note_stays(client, owner, staff_headers, room):
    check_in, check_out = stay()
    client.post("/api/bookings", json=guest(room_id=room.id, check_in=check_in, check_out=check_out))
    client.patch(f"/api/admin/rooms/{room.id}", headers=owner, json={"name": "Renamed room"})
    booking_id = client.get("/api/admin/bookings", headers=owner).json()["items"][0]["id"]
    url = "/api/admin/audit/remove"

    def log():
        return {i["action"]: i for i in client.get("/api/admin/audit", headers=owner).json()["items"]}

    before = log()
    made, renamed = before["booking.created"]["id"], before["room.update"]["id"]
    assert client.get(f"/api/admin/pos/bookings/{booking_id}", headers=owner).json()["history"][0]["id"] == made
    assert client.post(url, headers=staff_headers, json={"ids": [made]}).status_code == 403
    assert client.post(url, json={"ids": [made]}).status_code == 401
    assert client.post(url, headers=owner, json={"ids": []}).status_code == 422
    assert client.post(url, headers=owner, json={"ids": [made, renamed]}).status_code == 400  # all or nothing
    assert "booking.created" in log()

    assert client.post(url, headers=owner, json={"ids": [made]}).json() == {"removed": 1}
    after = log()
    assert "booking.created" not in after and "room.update" in after
    note = after["audit.remove"]
    assert note["summary"] == "Removed 1 booking log entry" and note["actor_email"] == ADMIN_EMAIL and note["details"] == {"booking_ids": [booking_id]}
    assert client.get(f"/api/admin/pos/bookings/{booking_id}", headers=owner).json()["history"] == []
    assert client.get(f"/api/admin/bookings/{booking_id}", headers=owner).status_code == 200  # the booking itself stays
    assert client.post(url, headers=owner, json={"ids": [note["id"]]}).status_code == 400  # the note cannot be removed
    assert client.post(url, headers=owner, json={"ids": [made]}).status_code == 404
