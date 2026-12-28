from datetime import datetime

import pytest

from app.main import app
from app.services.biometric import DeviceError, DeviceScan, DeviceUser, NumberTaken, get_gateway
from tests.conftest import bearer

BASE = "/api/admin/biometric"


class FakeGateway:
    """A terminal that lives in memory."""

    def __init__(self):
        self.users: dict[int, str] = {}
        self.marked: set[int] = set()  # people carrying the old "disabled" mark
        self.fingers: set[int] = set()  # people with an enrolled fingerprint
        self.scan_log: list[DeviceScan] = []
        self.down = False

    def _check(self):
        if self.down:
            raise DeviceError("Could not reach the device at test.")

    async def info(self, device):
        self._check()
        return "Fake terminal, serial 123"

    async def list_users(self, device):
        self._check()
        return [DeviceUser(uid, name, marked=uid in self.marked) for uid, name in self.users.items()]

    async def set_user(self, device, uid, name, new=False):
        self._check()
        if new and uid in self.users:
            raise NumberTaken(uid)
        self.users[uid] = name
        self.marked.discard(uid)

    async def delete_user(self, device, uid):
        self._check()
        self.users.pop(uid, None)
        self.marked.discard(uid)
        self.fingers.discard(uid)  # deleting a person on the device also deletes their fingerprint

    def can_scan(self, uid):
        return uid in self.users and uid in self.fingers

    async def scans(self, device):
        self._check()
        return list(self.scan_log)


@pytest.fixture
def fake():
    gw = FakeGateway()
    app.dependency_overrides[get_gateway] = lambda: gw
    yield gw
    app.dependency_overrides.pop(get_gateway, None)


@pytest.fixture
def device(client, admin_headers, fake):
    res = client.post(f"{BASE}/devices", headers=admin_headers, json={"name": "Front gate", "ip_address": "192.168.1.50", "location": "Lobby"})
    assert res.status_code == 201, res.text
    return res.json()


def test_requires_admin_login_and_blocks_staff(client, admin_headers, fake):
    assert client.get(f"{BASE}/devices").status_code == 401
    client.post("/api/admin/staff", headers=admin_headers, json={"email": "d@example.com", "full_name": "Desk", "password": "front-desk-2026"})
    client.post("/api/admin/auth/login", json={"email": "d@example.com", "password": "front-desk-2026", "portal": "staff"})
    staff = bearer(client)
    for path in ("/devices", "/users", "/attendance"):
        assert client.get(BASE + path, headers=staff).status_code == 403, path
    assert client.post(f"{BASE}/devices", headers=staff, json={"name": "x", "ip_address": "10.0.0.1"}).status_code == 403


def test_device_crud_and_validation(client, admin_headers, device):
    assert device["status"] == "unknown" and device["port"] == 4370 and device["user_count"] == 0
    dup = client.post(f"{BASE}/devices", headers=admin_headers, json={"name": "Again", "ip_address": "192.168.1.50"})
    assert dup.status_code == 409
    for bad in ({"name": "", "ip_address": "10.0.0.2"}, {"name": "x", "ip_address": "not an address!"}, {"name": "x", "ip_address": "10.0.0.2", "port": 70000}):
        assert client.post(f"{BASE}/devices", headers=admin_headers, json=bad).status_code == 422, bad
    assert client.post(f"{BASE}/devices", headers=admin_headers, json={"name": "Back", "ip_address": "zk.local"}).status_code == 201

    upd = client.patch(f"{BASE}/devices/{device['id']}", headers=admin_headers, json={"name": "Main gate", "ip_address": "10.0.0.9"})
    assert upd.status_code == 200 and upd.json()["name"] == "Main gate" and upd.json()["ip_address"] == "10.0.0.9"
    assert len(client.get(f"{BASE}/devices", headers=admin_headers).json()) == 2
    assert client.get(f"{BASE}/devices/999", headers=admin_headers).status_code == 404
    assert client.delete(f"{BASE}/devices/{device['id']}", headers=admin_headers).status_code == 204
    assert client.get(f"{BASE}/devices/{device['id']}", headers=admin_headers).status_code == 404


def test_test_connection_online_and_offline(client, admin_headers, device, fake):
    ok = client.post(f"{BASE}/devices/{device['id']}/test", headers=admin_headers).json()
    assert ok["ok"] and ok["device"]["status"] == "online" and ok["device"]["last_seen_at"]
    fake.down = True
    bad = client.post(f"{BASE}/devices/{device['id']}/test", headers=admin_headers).json()
    assert not bad["ok"] and bad["device"]["status"] == "offline" and bad["device"]["last_error"]


def test_add_edit_deactivate_delete_user_reach_the_device(client, admin_headers, device, fake):
    made = client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "  Sita Rai "})
    assert made.status_code == 201, made.text
    user = made.json()
    assert user["name"] == "Sita Rai" and user["device_uid"] == 1 and user["on_device"] and user["device_name"] == "Front gate"
    assert fake.users == {1: "Sita Rai"}

    # a second user takes the next number; a taken number is refused
    assert client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "Ram"}).json()["device_uid"] == 2
    assert client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "Hari", "device_uid": 2}).status_code == 409
    assert client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "X", "device_uid": 70000}).status_code == 422
    assert client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": 999, "name": "X"}).status_code == 404

    # rename goes to the device; there is no switching off any more
    assert client.patch(f"{BASE}/users/{user['id']}", headers=admin_headers, json={"name": "Sita R"}).json()["name"] == "Sita R"
    assert fake.users[1] == "Sita R"
    assert client.patch(f"{BASE}/users/{user['id']}", headers=admin_headers, json={"is_active": False}).status_code == 422

    listing = client.get(f"{BASE}/users", headers=admin_headers, params={"q": "sita"}).json()
    assert listing["total"] == 1 and listing["items"][0]["id"] == user["id"]

    assert client.delete(f"{BASE}/users/{user['id']}", headers=admin_headers).status_code == 204
    assert 1 not in fake.users
    assert client.get(f"{BASE}/users/{user['id']}", headers=admin_headers).status_code == 404
    assert client.get(f"{BASE}/devices/{device['id']}", headers=admin_headers).json()["user_count"] == 1


def test_device_down_changes_nothing(client, admin_headers, device, fake):
    user = client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "Sita"}).json()
    fake.down = True
    assert client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "New"}).status_code == 502
    assert client.patch(f"{BASE}/users/{user['id']}", headers=admin_headers, json={"name": "Renamed"}).status_code == 502
    assert client.delete(f"{BASE}/users/{user['id']}", headers=admin_headers).status_code == 502
    fake.down = False
    users = client.get(f"{BASE}/users", headers=admin_headers).json()
    assert users["total"] == 1 and users["items"][0]["name"] == "Sita" and users["items"][0]["on_device"]
    assert client.get(f"{BASE}/devices/{device['id']}", headers=admin_headers).json()["status"] == "offline"


def test_sync_pulls_users_pushes_users_and_records_attendance(client, admin_headers, device, fake):
    fake.users = {5: "Gita", 6: "Mohan"}
    app_user = client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "Local", "device_uid": 9}).json()
    fake.users.pop(9)  # the terminal lost them (for example it was wiped)
    fake.scan_log = [
        DeviceScan(5, datetime(2026, 12, 18, 9, 0, 0)),
        DeviceScan(5, datetime(2026, 12, 18, 9, 0, 20)),  # double tap: ignored
        DeviceScan(5, datetime(2026, 12, 18, 17, 30, 0)),
        DeviceScan(6, datetime(2026, 12, 18, 8, 45, 0)),
        DeviceScan(77, datetime(2026, 12, 18, 8, 0, 0)),  # unknown person: ignored
    ]
    res = client.post(f"{BASE}/devices/{device['id']}/sync", headers=admin_headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["users_from_device"] == 2 and body["users_sent_to_device"] == 1 and body["attendance_added"] == 3
    assert body["device"]["status"] == "online" and body["device"]["last_sync_at"] and body["device"]["user_count"] == 3
    assert fake.users[9] == "Local" and app_user["device_uid"] == 9

    rows = client.get(f"{BASE}/attendance", headers=admin_headers).json()
    assert rows["total"] == 2
    gita = next(r for r in rows["items"] if r["user_name"] == "Gita")
    # Asia/Kathmandu is UTC+5:45
    assert gita["check_in"].startswith("2026-12-18T03:15:00") and gita["check_out"].startswith("2026-12-18T11:45:00")
    assert gita["day"] == "2026-12-18" and gita["device_name"] == "Front gate"

    # syncing again changes nothing
    again = client.post(f"{BASE}/devices/{device['id']}/sync", headers=admin_headers).json()
    assert again["users_from_device"] == 0 and again["users_sent_to_device"] == 0 and again["attendance_added"] == 0
    assert fake.users == {5: "Gita", 6: "Mohan", 9: "Local"}

    # filters
    assert client.get(f"{BASE}/attendance", headers=admin_headers, params={"date_from": "2026-12-19"}).json()["total"] == 0
    assert client.get(f"{BASE}/attendance", headers=admin_headers, params={"user_id": gita["user_id"]}).json()["total"] == 1


def test_sync_clears_the_old_disabled_mark_that_locks_the_device_menu(client, admin_headers, device, fake):
    fake.users, fake.marked, fake.fingers = {109: "Ram", 110: "Apil"}, {109}, {109, 110}
    body = client.post(f"{BASE}/devices/{device['id']}/sync", headers=admin_headers).json()
    assert body["users_from_device"] == 2 and body["users_sent_to_device"] == 1
    assert fake.marked == set() and fake.can_scan(109) and fake.can_scan(110)  # fingerprints untouched
    again = client.post(f"{BASE}/devices/{device['id']}/sync", headers=admin_headers).json()
    assert again["users_sent_to_device"] == 0


def test_delete_removes_the_person_and_their_fingerprint_from_the_device(client, admin_headers, device, fake):
    user = client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "Ram"}).json()
    fake.fingers.add(user["device_uid"])
    assert fake.can_scan(user["device_uid"])
    assert client.delete(f"{BASE}/users/{user['id']}", headers=admin_headers).status_code == 204
    assert not fake.can_scan(user["device_uid"]) and user["device_uid"] not in fake.users


def test_sync_when_device_down_and_when_switched_off(client, admin_headers, device, fake):
    fake.down = True
    assert client.post(f"{BASE}/devices/{device['id']}/sync", headers=admin_headers).status_code == 502
    assert client.get(f"{BASE}/devices/{device['id']}", headers=admin_headers).json()["status"] == "offline"
    fake.down = False
    client.patch(f"{BASE}/devices/{device['id']}", headers=admin_headers, json={"is_active": False})
    assert client.post(f"{BASE}/devices/{device['id']}/sync", headers=admin_headers).status_code == 409
    assert client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "X"}).status_code == 409


def test_deleting_device_removes_its_users_and_attendance(client, admin_headers, device, fake):
    fake.users = {1: "A"}
    fake.scan_log = [DeviceScan(1, datetime(2026, 12, 18, 9, 0, 0))]
    client.post(f"{BASE}/devices/{device['id']}/sync", headers=admin_headers)
    assert client.get(f"{BASE}/attendance", headers=admin_headers).json()["total"] == 1
    assert client.delete(f"{BASE}/devices/{device['id']}", headers=admin_headers).status_code == 204
    assert client.get(f"{BASE}/users", headers=admin_headers).json()["total"] == 0
    assert client.get(f"{BASE}/attendance", headers=admin_headers).json()["total"] == 0


def test_changes_are_written_to_the_audit_log(client, admin_headers, device, fake):
    client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "Sita"})
    log = client.get("/api/admin/audit", headers=admin_headers).json()["items"]
    actions = {row["action"] for row in log}
    assert {"biometric.device_add", "biometric.user_add"} <= actions


def test_adding_a_number_already_on_the_device_is_refused(client, admin_headers, device, fake):
    fake.users = {1: "Not synced yet"}
    res = client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "New"})
    assert res.status_code == 409 and "Sync now" in res.json()["detail"]
    assert fake.users == {1: "Not synced yet"}
    assert client.get(f"{BASE}/users", headers=admin_headers).json()["total"] == 0


def test_background_sync_skips_a_device_that_is_busy():
    import asyncio

    from app.services.biometric import device_lock

    async def scenario():
        async with device_lock(42) as first:
            async with device_lock(42, wait=False) as second:
                return first, second

    assert asyncio.run(scenario()) == (True, False)
