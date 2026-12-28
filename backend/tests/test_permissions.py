"""Account types (owner, manager, reception, waiter, store) and the parts each person may open."""
from app.core.permissions import ALL_PERMISSIONS, USER_TYPES
from tests.conftest import bearer

STAFF = "/api/admin/staff"
OPS = "/api/admin/pos"
PASSWORD = "front-desk-2026"


def add(client, admin_headers, user_type, **extra):
    body = {"email": f"{user_type}-user@example.com", "full_name": user_type.title(), "password": PASSWORD, "user_type": user_type, **extra}
    res = client.post(STAFF, headers=admin_headers, json=body)
    assert res.status_code == 201, res.text
    return res.json()


def sign_in(client, user_type, portal="staff"):
    res = client.post("/api/admin/auth/login", json={"email": f"{user_type}-user@example.com", "password": PASSWORD, "portal": portal})
    assert res.status_code == 200, res.text
    return bearer(client)


def can(client, headers, method, path) -> bool:
    return getattr(client, method)(path, headers=headers).status_code != 403


def test_options_list_the_ticks_and_the_types(client, admin_headers):
    opts = client.get(f"{STAFF}/options", headers=admin_headers).json()
    keys = [i["key"] for g in opts["groups"] for i in g["items"]]
    assert keys == ALL_PERMISSIONS
    assert {"Overview", "Hotel", "Restaurant", "People", "System"} <= {g["group"] for g in opts["groups"]}
    assert [t["key"] for t in opts["types"]] == ["owner", "manager", "reception", "waiter", "kitchen", "store"]
    assert opts["can_add_owner"] is True and set(opts["can_grant"]) == set(ALL_PERMISSIONS)


def test_each_type_starts_with_its_usual_ticks(client, admin_headers):
    for t in ("manager", "reception", "waiter", "kitchen", "store"):
        person = add(client, admin_headers, t)
        assert person["user_type"] == t and person["role"] == "staff"
        assert person["permissions"] == USER_TYPES[t]["permissions"]
    assert "settings" not in USER_TYPES["manager"]["permissions"] and "staff" in USER_TYPES["manager"]["permissions"]
    owner = add(client, admin_headers, "owner")
    assert owner["role"] == "admin" and owner["permissions"] == ALL_PERMISSIONS


def test_ticks_decide_what_a_person_can_open(client, admin_headers):
    add(client, admin_headers, "waiter")
    add(client, admin_headers, "store")
    add(client, admin_headers, "manager")

    waiter = sign_in(client, "waiter")
    assert can(client, waiter, "get", f"{OPS}/tables") and can(client, waiter, "get", f"{OPS}/menu")
    assert not can(client, waiter, "get", f"{OPS}/inventory")
    assert not can(client, waiter, "get", f"{OPS}/reports/sales")
    assert not can(client, waiter, "get", "/api/admin/menu")  # editing the website menu is a different tick
    assert not can(client, waiter, "get", STAFF)

    store = sign_in(client, "store")
    assert can(client, store, "get", f"{OPS}/inventory")
    assert not can(client, store, "get", f"{OPS}/tables")
    assert not can(client, store, "get", "/api/admin/bookings")

    manager = sign_in(client, "manager")
    for method, path in [("get", f"{OPS}/inventory"), ("get", f"{OPS}/payroll/employees"), ("get", "/api/admin/menu"),
                         ("get", "/api/admin/rooms"), ("get", "/api/admin/audit"), ("get", "/api/admin/biometric/devices"),
                         ("get", "/api/admin/bookings"), ("get", f"{OPS}/reports/sales")]:
        assert can(client, manager, method, path), path
    assert client.put(f"{OPS}/settings", headers=manager, json={"vat_rate": 13}).status_code == 403
    assert not can(client, manager, "post", f"{OPS}/rooms")  # "Rooms & tables" in Settings


def test_the_owner_can_tick_and_untick_any_part(client, admin_headers):
    person = add(client, admin_headers, "waiter")
    waiter = sign_in(client, "waiter")
    assert not can(client, waiter, "get", f"{OPS}/inventory")

    # tick Stock, untick Restaurant till
    res = client.patch(f"{STAFF}/{person['id']}", headers=admin_headers, json={"permissions": ["stock", "account", "bogus"]})
    assert res.status_code == 422  # unknown part
    res = client.patch(f"{STAFF}/{person['id']}", headers=admin_headers, json={"permissions": ["stock", "account"]})
    assert res.status_code == 200 and res.json()["permissions"] == ["stock", "account"] and res.json()["user_type"] == "waiter"
    assert can(client, waiter, "get", f"{OPS}/inventory")  # takes effect at once, no new login
    assert not can(client, waiter, "get", f"{OPS}/tables")

    # changing the type brings that type's usual ticks
    res = client.patch(f"{STAFF}/{person['id']}", headers=admin_headers, json={"user_type": "reception"})
    assert res.json()["permissions"] == USER_TYPES["reception"]["permissions"]


def test_someone_cannot_hand_out_more_than_they_have(client, admin_headers):
    add(client, admin_headers, "manager")
    boss = sign_in(client, "manager")
    opts = client.get(f"{STAFF}/options", headers=boss).json()
    assert "settings" not in opts["can_grant"] and opts["can_add_owner"] is False
    assert [t["key"] for t in opts["types"]] == ["manager", "reception", "waiter", "kitchen", "store"]

    body = {"email": "x@example.com", "full_name": "X", "password": PASSWORD}
    assert client.post(STAFF, headers=boss, json={**body, "user_type": "waiter", "permissions": ["pos", "settings"]}).status_code == 403
    assert client.post(STAFF, headers=boss, json={**body, "user_type": "owner"}).status_code == 403
    assert client.post(STAFF, headers=boss, json={**body, "user_type": "waiter"}).status_code == 201

    owner_id = client.get("/api/admin/auth/me", headers=admin_headers).json()["id"]
    assert client.patch(f"{STAFF}/{owner_id}", headers=boss, json={"password": "another-pass-2026"}).status_code == 403
    assert client.delete(f"{STAFF}/{owner_id}", headers=boss).status_code == 403

    # nobody changes their own access, so a manager cannot untick the limits placed on them
    me = client.get("/api/admin/auth/me", headers=boss).json()
    assert client.patch(f"{STAFF}/{me['id']}", headers=boss, json={"permissions": ALL_PERMISSIONS}).status_code == 400


def test_an_owner_always_has_every_part(client, admin_headers):
    owner = add(client, admin_headers, "owner")
    assert client.patch(f"{STAFF}/{owner['id']}", headers=admin_headers, json={"permissions": ["pos"]}).status_code == 400
    assert client.patch(f"{STAFF}/{owner['id']}", headers=admin_headers, json={"user_type": "waiter"}).status_code == 400
    admin2 = sign_in(client, "owner", portal="admin")
    me = client.get("/api/admin/auth/me", headers=admin2).json()
    assert me["permissions"] == ALL_PERMISSIONS
    assert client.put(f"{OPS}/settings", headers=admin2, json={"service_rate": 5}).status_code == 200


def test_me_tells_the_page_what_to_show(client, admin_headers):
    add(client, admin_headers, "store")
    store = sign_in(client, "store")
    me = client.get("/api/admin/auth/me", headers=store).json()
    assert me["user_type"] == "store" and me["permissions"] == ["stock", "account"]
    assert client.get(f"{OPS}/me", headers=store).json()["modules"] == ["inventory"]
