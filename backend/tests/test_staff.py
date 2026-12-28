from tests.conftest import bearer, guest, keep_room, stay

ADMIN_ONLY = [
    ("get", "/api/admin/dashboard/summary"),
    ("get", "/api/admin/rooms"),
    ("get", "/api/admin/menu"),
    ("get", "/api/admin/gallery"),
    ("get", "/api/admin/rates"),
    ("get", "/api/admin/staff"),
]


def login(client, email, password, portal):
    return client.post("/api/admin/auth/login", json={"email": email, "password": password, "portal": portal})


def test_staff_accounts_and_limits(client, admin_headers, room, db):
    # The owner adds a staff account
    made = client.post("/api/admin/staff", headers=admin_headers, json={"email": "Desk@Example.com", "full_name": "Front desk", "password": "front-desk-2026"})
    assert made.status_code == 201, made.text
    assert made.json()["email"] == "desk@example.com"
    assert client.post("/api/admin/staff", headers=admin_headers, json={"email": "desk@example.com", "full_name": "Again", "password": "front-desk-2026"}).status_code == 409
    assert client.post("/api/admin/staff", headers=admin_headers, json={"email": "x@example.com", "full_name": "Weak", "password": "short"}).status_code == 422

    # Staff sign in on the staff page only
    assert login(client, "desk@example.com", "front-desk-2026", "admin").status_code == 401
    res = login(client, "desk@example.com", "front-desk-2026", "staff")
    assert res.status_code == 200 and res.json()["admin"]["role"] == "staff"
    staff = bearer(client)

    # ...and admins on the admin page only
    me = client.get("/api/admin/auth/me", headers=admin_headers).json()
    assert me["role"] == "admin"
    assert login(client, me["email"], "correct-horse-42", "staff").status_code == 401

    # Staff can work with bookings
    check_in, check_out = stay()
    client.post("/api/bookings", json=guest(room_id=room.id, check_in=check_in, check_out=check_out))
    listing = client.get("/api/admin/bookings", headers=staff)
    assert listing.status_code == 200 and listing.json()["total"] == 1
    booking_id = listing.json()["items"][0]["id"]
    keep_room(client, db, staff, booking_id)
    assert client.patch(f"/api/admin/bookings/{booking_id}", headers=staff, json={"status": "confirmed"}).status_code == 200
    assert client.post(f"/api/admin/bookings/{booking_id}/payment", headers=staff, json={"paid": True}).json()["payment_status"] == "paid"

    # ...but nothing else
    for method, path in ADMIN_ONLY:
        assert getattr(client, method)(path, headers=staff).status_code == 403, path
    assert client.post("/api/admin/rooms", headers=staff, json={}).status_code == 403
    assert client.get("/api/admin/staff").status_code == 401


def test_owner_can_pause_reset_and_remove_staff(client, admin_headers):
    staff_id = client.post("/api/admin/staff", headers=admin_headers, json={"email": "a@example.com", "full_name": "A", "password": "front-desk-2026"}).json()["id"]
    assert login(client, "a@example.com", "front-desk-2026", "staff").status_code == 200
    mine = bearer(client)
    assert client.get("/api/admin/bookings", headers=mine).status_code == 200

    # Pausing the account stops the session and the login
    client.patch(f"/api/admin/staff/{staff_id}", headers=admin_headers, json={"is_active": False})
    assert client.get("/api/admin/bookings", headers=mine).status_code == 401
    assert login(client, "a@example.com", "front-desk-2026", "staff").status_code == 401
    client.patch(f"/api/admin/staff/{staff_id}", headers=admin_headers, json={"is_active": True})

    # A new password replaces the old one
    assert client.patch(f"/api/admin/staff/{staff_id}", headers=admin_headers, json={"password": "another-pass-2026"}).status_code == 200
    assert login(client, "a@example.com", "front-desk-2026", "staff").status_code == 401
    assert login(client, "a@example.com", "another-pass-2026", "staff").status_code == 200

    assert client.delete(f"/api/admin/staff/{staff_id}", headers=admin_headers).status_code == 204
    assert [u["role"] for u in client.get("/api/admin/staff", headers=admin_headers).json()] == ["admin"]  # only the owner is left
    # Nobody can delete or pause their own account
    me_id = client.get("/api/admin/auth/me", headers=admin_headers).json()["id"]
    assert client.delete(f"/api/admin/staff/{me_id}", headers=admin_headers).status_code == 400
    assert client.patch(f"/api/admin/staff/{me_id}", headers=admin_headers, json={"is_active": False}).status_code == 400
