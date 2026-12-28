"""Push mode (ADMS): the device calls the website. These tests play the device's side of the conversation."""

import pytest

BASE = "/api/admin/biometric"
SN = "CQZ7224160069"


@pytest.fixture
def device(client, admin_headers):
    res = client.post(f"{BASE}/devices", headers=admin_headers, json={"name": "Staff door", "mode": "push", "serial_number": SN.lower()})
    assert res.status_code == 201, res.text
    return res.json()


def attlog(*rows):
    return "\n".join(f"{pin}\t{at}\t0\t1\t0\t0\t0" for pin, at in rows) + "\n"


def test_add_push_device_needs_serial_not_address(client, admin_headers, device):
    assert device["mode"] == "push" and device["serial_number"] == SN and device["ip_address"] is None
    assert device["status"] == "unknown"
    res = client.post(f"{BASE}/devices", headers=admin_headers, json={"name": "x", "mode": "push"})
    assert res.status_code == 422
    res = client.post(f"{BASE}/devices", headers=admin_headers, json={"name": "x", "mode": "push", "serial_number": "bad serial!"})
    assert res.status_code == 422
    res = client.post(f"{BASE}/devices", headers=admin_headers, json={"name": "Again", "mode": "push", "serial_number": SN})
    assert res.status_code == 409
    # an ordinary (pull) device still needs its address
    assert client.post(f"{BASE}/devices", headers=admin_headers, json={"name": "x"}).status_code == 422
    # a second push device with its own serial is fine (no address clash)
    res = client.post(f"{BASE}/devices", headers=admin_headers, json={"name": "Kitchen", "mode": "push", "serial_number": "ABC123"})
    assert res.status_code == 201, res.text


def test_unknown_or_switched_off_device_gets_nothing(client, admin_headers, device):
    assert client.get("/iclock/cdata", params={"SN": "SOMEONEELSE"}).status_code == 404
    assert client.get("/iclock/cdata").status_code == 404
    res = client.post("/iclock/cdata", params={"SN": "SOMEONEELSE", "table": "ATTLOG"}, content=attlog((1, "2026-12-26 09:00:00")))
    assert res.status_code == 404
    client.patch(f"{BASE}/devices/{device['id']}", headers=admin_headers, json={"is_active": False})
    assert client.get("/iclock/getrequest", params={"SN": SN}).status_code == 404
    assert client.get(f"{BASE}/attendance", headers=admin_headers).json()["total"] == 0


def test_handshake_scans_and_attendance(client, admin_headers, device):
    res = client.get("/iclock/cdata", params={"SN": SN, "options": "all", "pushver": "2.4.1"})
    assert res.status_code == 200
    assert res.text.startswith(f"GET OPTION FROM: {SN}") and "Realtime=1" in res.text
    assert res.headers["content-type"].startswith("text/plain")

    check = client.post(f"{BASE}/devices/{device['id']}/test", headers=admin_headers).json()
    assert check["ok"] is True and check["device"]["status"] == "online"

    # someone enrolled on the device itself
    res = client.post("/iclock/cdata", params={"SN": SN, "table": "OPERLOG"},
                      content="USER PIN=7\tName=Sita\tPri=0\tPasswd=\tCard=\tGrp=1\nFP PIN=7\tFID=6\tSize=1000\tValid=1\tTMP=AAAA\nOPLOG 4\t0\t2026-12-26 08:00:00\t0\t0\t0\t0\n")
    assert res.status_code == 200 and res.text == "OK: 3"
    # scans: check-in, a double tap (ignored), check-out, and a number we never saw (kept as a new person)
    body = attlog((7, "2026-12-26 09:00:05"), (7, "2026-12-26 09:00:30"), (7, "2026-12-26 18:02:00"), (9, "2026-12-26 10:00:00"))
    res = client.post("/iclock/cdata", params={"SN": SN, "table": "ATTLOG", "Stamp": "9999"}, content=body)
    assert res.status_code == 200 and res.text == "OK: 4"
    # the device sends the same scans again (it does after a restart): nothing changes
    assert client.post("/iclock/cdata", params={"SN": SN, "table": "ATTLOG"}, content=body).status_code == 200

    users = {u["device_uid"]: u for u in client.get(f"{BASE}/users", headers=admin_headers).json()["items"]}
    assert users[7]["name"] == "Sita" and users[7]["on_device"] is True
    assert users[9]["name"] == "Device user 9"
    rows = {r["user_name"]: r for r in client.get(f"{BASE}/attendance", headers=admin_headers).json()["items"]}
    assert len(rows) == 2
    sita = rows["Sita"]
    assert sita["day"] == "2026-12-26"
    # the device keeps Kathmandu time (UTC+5:45)
    assert sita["check_in"].startswith("2026-12-26T03:15:05") and sita["check_out"].startswith("2026-12-26T12:17:00")
    assert rows["Device user 9"]["check_out"] is None

    # other uploads (photos and such) are accepted and ignored
    assert client.post("/iclock/cdata", params={"SN": SN, "table": "ATTPHOTO"}, content=b"\x00\x01").text == "OK: 1"


def test_people_added_on_the_website_reach_the_device(client, admin_headers, device):
    assert client.get("/iclock/getrequest", params={"SN": SN}).text == "OK"  # nothing to do yet

    ram = client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "Ram\tBahadur"}).json()
    assert ram["device_uid"] == 1 and ram["on_device"] is False
    assert client.get(f"{BASE}/devices/{device['id']}", headers=admin_headers).json()["pending_commands"] == 1
    # the number is taken now, even before the device has it
    assert client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "X", "device_uid": 1}).status_code == 409

    res = client.get("/iclock/getrequest", params={"SN": SN})
    cmd_id, command = res.text.strip().split(":", 2)[1:]
    assert res.text.startswith("C:")
    assert command == "DATA UPDATE USERINFO PIN=1\tName=Ram Bahadur\tPri=0\tPasswd=\tCard=\tGrp=1"
    assert client.get("/iclock/getrequest", params={"SN": SN}).text == "OK"  # handed over once

    res = client.post("/iclock/devicecmd", params={"SN": SN}, content=f"ID={cmd_id}&Return=0&CMD=DATA\n")
    assert res.status_code == 200 and res.text == "OK"
    ram = client.get(f"{BASE}/users/{ram['id']}", headers=admin_headers).json()
    assert ram["on_device"] is True
    assert client.get(f"{BASE}/devices/{device['id']}", headers=admin_headers).json()["pending_commands"] == 0

    # rename: only the name is sent, so rights set on the device stay
    client.patch(f"{BASE}/users/{ram['id']}", headers=admin_headers, json={"name": "Ram B."})
    res = client.get("/iclock/getrequest", params={"SN": SN})
    assert res.text.endswith(":DATA UPDATE USERINFO PIN=1\tName=Ram B.\n")
    rename_id = res.text.split(":")[1]

    # a refusal is shown on the device card
    client.post("/iclock/devicecmd", params={"SN": SN}, content=f"ID={rename_id}&Return=-1002&CMD=DATA")
    assert "refused" in client.get(f"{BASE}/devices/{device['id']}", headers=admin_headers).json()["last_error"]

    # delete: removed from the website at once, and from the device when it next asks
    assert client.delete(f"{BASE}/users/{ram['id']}", headers=admin_headers).status_code == 204
    assert client.get("/iclock/getrequest", params={"SN": SN}).text.endswith(":DATA DELETE USERINFO PIN=1\n")


def test_sync_resends_missing_people_and_asks_for_new_scans(client, admin_headers, device):
    client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "Hari"})
    client.get("/iclock/getrequest", params={"SN": SN})  # handed over, but the device never answers
    res = client.post(f"{BASE}/devices/{device['id']}/sync", headers=admin_headers)
    assert res.status_code == 200 and res.json()["users_sent_to_device"] == 1
    text = client.get("/iclock/getrequest", params={"SN": SN}).text
    assert "DATA UPDATE USERINFO PIN=1\tName=Hari" in text and text.endswith(":CHECK\n")


def test_commands_of_one_device_are_not_given_to_another(client, admin_headers, device):
    client.post(f"{BASE}/devices", headers=admin_headers, json={"name": "Other", "mode": "push", "serial_number": "OTHER1"})
    client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "Gita"})
    assert client.get("/iclock/getrequest", params={"SN": "OTHER1"}).text == "OK"
    cmd_id = client.get("/iclock/getrequest", params={"SN": SN}).text.split(":")[1]
    # the other device cannot answer for it
    client.post("/iclock/devicecmd", params={"SN": "OTHER1"}, content=f"ID={cmd_id}&Return=0&CMD=DATA")
    assert client.get(f"{BASE}/users", headers=admin_headers).json()["items"][0]["on_device"] is False


def test_switch_device_between_modes(client, admin_headers, device):
    res = client.patch(f"{BASE}/devices/{device['id']}", headers=admin_headers, json={"mode": "pull"})
    assert res.status_code == 422  # a pull device needs an address
    res = client.patch(f"{BASE}/devices/{device['id']}", headers=admin_headers, json={"mode": "pull", "ip_address": "192.168.1.60"})
    assert res.status_code == 200 and res.json()["serial_number"] is None and res.json()["ip_address"] == "192.168.1.60"
    res = client.patch(f"{BASE}/devices/{device['id']}", headers=admin_headers, json={"mode": "push", "serial_number": SN})
    assert res.status_code == 200 and res.json()["ip_address"] is None and res.json()["status"] == "unknown"
