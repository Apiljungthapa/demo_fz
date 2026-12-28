"""Attendance for a hotel open around the clock: scans pair in order into shifts (app/services/attendance.py).

The device's side is played through the push endpoints (/iclock), the way the hotel's terminal sends scans.
Times are the hotel's local time (Asia/Kathmandu, UTC+5:45), as the device keeps them.
"""

from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import settings
from app.services.attendance import pair

BASE = "/api/admin/biometric"
SN = "TEST000000001"


def T(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%d %H:%M")


@pytest.fixture
def device(client, admin_headers):
    res = client.post(f"{BASE}/devices", headers=admin_headers, json={"name": "Staff door", "mode": "push", "serial_number": SN})
    assert res.status_code == 201, res.text
    return res.json()


def scan(client, *times: str, pin: int = 7):
    body = "".join(f"{pin}\t{t}:00\t0\t1\t0\t0\n" for t in times)
    res = client.post("/iclock/cdata", params={"SN": SN, "table": "ATTLOG"}, content=body)
    assert res.status_code == 200, res.text


def shifts(client, headers, **params):
    """Oldest first, as (day, check-in, check-out, hours, status) in local time."""
    items = client.get(f"{BASE}/attendance", headers=headers, params={"page_size": 100, **params}).json()["items"]

    def local(iso):
        return datetime.fromisoformat(iso).astimezone(settings.tz).strftime("%m-%d %H:%M") if iso else None

    return [(r["day"], local(r["check_in"]), local(r["check_out"]), r["hours"], r["status"]) for r in reversed(items)]


# ----- The rules on their own -----------------------------------------------------------------------------------------


def test_pairing_rules():
    # the night shift from the hotel's example: in at 22:00, out at 06:00, in at 14:00, out at 22:00
    got = pair([T("2026-11-27 22:00"), T("2026-11-28 06:00"), T("2026-11-28 14:00"), T("2026-11-28 22:00")])
    assert [(s.check_in.hour, s.check_out.hour, s.missed_checkout) for s in got] == [(22, 6, False), (14, 22, False)]

    # forgot to check out at 06:00: the 14:00 scan (16 hours later) starts a new shift instead of closing the old one
    got = pair([T("2026-11-27 22:00"), T("2026-11-28 14:00"), T("2026-11-28 22:00")])
    assert [(s.check_in.hour, s.check_out and s.check_out.hour, s.missed_checkout) for s in got] == [(22, None, True), (14, 22, False)]

    # a long double shift under the limit is still one shift
    got = pair([T("2026-11-28 06:00"), T("2026-11-28 19:59")])
    assert len(got) == 1 and got[0].check_out == T("2026-11-28 19:59")

    # double taps within 5 minutes count once, at check-in and at check-out
    got = pair([T("2026-11-28 09:00"), T("2026-11-28 09:02"), T("2026-11-28 17:00"), T("2026-11-28 17:04")])
    assert [(s.check_in, s.check_out) for s in got] == [(T("2026-11-28 09:00"), T("2026-11-28 17:00"))]

    # order of arrival does not matter
    assert pair([T("2026-11-28 06:00"), T("2026-11-27 22:00")])[0].check_in == T("2026-11-27 22:00")


# ----- Through the device and the admin screens ---------------------------------------------------------------------


def test_night_shift_is_one_shift_on_the_day_it_started(client, admin_headers, device):
    scan(client, "2026-11-27 22:00", "2026-11-28 06:00", "2026-11-28 14:00", "2026-11-28 22:00")
    assert shifts(client, admin_headers) == [
        ("2026-11-27", "11-27 22:00", "11-28 06:00", 8.0, "complete"),
        ("2026-11-28", "11-28 14:00", "11-28 22:00", 8.0, "complete"),
    ]
    # the date filter goes by the day a shift started
    assert len(shifts(client, admin_headers, date_from="2026-11-27", date_to="2026-11-27")) == 1


def test_forgotten_checkout_is_flagged_and_does_not_turn_later_scans_around(client, admin_headers, device):
    scan(client, "2026-11-27 22:00", "2026-11-28 14:00", "2026-11-28 22:00", "2026-11-29 22:00", "2026-11-30 06:00")
    assert shifts(client, admin_headers) == [
        ("2026-11-27", "11-27 22:00", None, None, "missed_checkout"),
        ("2026-11-28", "11-28 14:00", "11-28 22:00", 8.0, "complete"),
        ("2026-11-29", "11-29 22:00", "11-30 06:00", 8.0, "complete"),
    ]


def test_split_shift_gives_two_shifts_the_same_day(client, admin_headers, device):
    scan(client, "2026-11-28 06:00", "2026-11-28 10:00", "2026-11-28 16:00", "2026-11-28 22:00")
    assert [(s[0], s[3]) for s in shifts(client, admin_headers)] == [("2026-11-28", 4.0), ("2026-11-28", 6.0)]


def test_scans_arriving_late_or_twice_land_in_the_right_place(client, admin_headers, device):
    # the device was offline: the morning check-out arrives first, the evening check-in later
    scan(client, "2026-11-28 06:00")
    scan(client, "2026-11-27 22:00")
    scan(client, "2026-11-28 06:00", "2026-11-27 22:00")  # and then it sends its whole log again
    assert shifts(client, admin_headers) == [("2026-11-27", "11-27 22:00", "11-28 06:00", 8.0, "complete")]


def test_open_shift_is_working_until_the_limit_then_missed(client, admin_headers, device):
    now = datetime.now(settings.tz).replace(tzinfo=None, second=0, microsecond=0)
    scan(client, (now - timedelta(hours=20)).strftime("%Y-%m-%d %H:%M"), pin=1)  # never checked out
    scan(client, (now - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M"), pin=2)  # at work right now
    rows = {r["user_name"]: r for r in client.get(f"{BASE}/attendance", headers=admin_headers).json()["items"]}
    assert rows["Device user 1"]["status"] == "missed_checkout" and rows["Device user 2"]["status"] == "working"


def test_admin_fixes_a_missed_checkout_and_a_mistaken_tap(client, admin_headers, device):
    scan(client, "2026-11-20 22:00", "2026-11-21 14:00", "2026-11-21 22:00")
    user_id = client.get(f"{BASE}/users", headers=admin_headers).json()["items"][0]["id"]

    # add the 06:00 check-out the person forgot: the night shift is complete, the afternoon shift unchanged
    res = client.post(f"{BASE}/users/{user_id}/scans", headers=admin_headers, json={"at": "2026-11-21T06:00"})
    assert res.status_code == 201 and res.json()["source"] == "manual"
    got = shifts(client, admin_headers)
    assert got == [
        ("2026-11-20", "11-20 22:00", "11-21 06:00", 8.0, "complete"),
        ("2026-11-21", "11-21 14:00", "11-21 22:00", 8.0, "complete"),
    ]
    assert client.get(f"{BASE}/attendance", headers=admin_headers).json()["items"][1]["source"] == "manual"
    assert client.post(f"{BASE}/users/{user_id}/scans", headers=admin_headers, json={"at": "2026-11-21T06:00"}).status_code == 409
    future = (datetime.now(settings.tz) + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    assert client.post(f"{BASE}/users/{user_id}/scans", headers=admin_headers, json={"at": future}).status_code == 422

    # a tap by mistake at 15:00 would turn the day around (15:00 would close the 14:00 shift) ...
    scan(client, "2026-11-21 15:00")
    assert shifts(client, admin_headers)[1][2] == "11-21 15:00"
    # ... so the admin sets it aside, and the day is right again
    scans = client.get(f"{BASE}/users/{user_id}/scans", headers=admin_headers, params={"date_from": "2026-11-21", "date_to": "2026-11-21"}).json()
    assert [datetime.fromisoformat(s["at"]).astimezone(settings.tz).strftime("%H:%M") for s in scans] == ["06:00", "14:00", "15:00", "22:00"]
    mistake = scans[2]
    res = client.patch(f"{BASE}/scans/{mistake['id']}", headers=admin_headers, json={"ignored": True})
    assert res.status_code == 200 and res.json()["ignored"] is True
    assert shifts(client, admin_headers) == got
    # the device resending its log does not bring it back
    scan(client, "2026-11-21 15:00")
    assert shifts(client, admin_headers) == got

    # both fixes are in the activity log
    log = {i["action"] for i in client.get("/api/admin/audit", headers=admin_headers, params={"page_size": 50}).json()["items"]}
    assert {"biometric.scan_add", "biometric.scan_update"} <= log


def test_scan_fixing_needs_biometric_permission(client, admin_headers, staff_headers, device):
    scan(client, "2026-11-20 09:00")
    user_id = client.get(f"{BASE}/users", headers=admin_headers).json()["items"][0]["id"]
    assert client.post(f"{BASE}/users/{user_id}/scans", headers=staff_headers, json={"at": "2026-11-20T17:00"}).status_code == 403
    assert client.get(f"{BASE}/users/{user_id}/scans", headers=staff_headers, params={"date_from": "2026-11-28", "date_to": "2026-11-28"}).status_code == 403


def test_payroll_pays_the_hours_of_each_shift(client, admin_headers, device):
    OPS = "/api/admin/pos"
    emp = {"code": "E1", "name": "Sita Rai", "monthly_salary": 30000, "biometric_uid": 7, "required_daily_hours": 6}
    assert client.post(f"{OPS}/payroll/employees", headers=admin_headers, json=emp).status_code == 200
    # a split shift on the 28th (4 + 6 hours, not the 16 hours from first to last scan), and a night shift
    # from the 29th into the 30th that counts on the 29th
    scan(client, "2026-11-28 06:00", "2026-11-28 10:00", "2026-11-28 16:00", "2026-11-28 22:00", "2026-11-29 22:00", "2026-11-30 06:00")
    res = client.post(f"{OPS}/payroll/attendance/from-biometric", headers=admin_headers, json={"start": "2026-11-28", "end": "2026-11-30"})
    assert res.status_code == 200 and res.json()["created"] == 2, res.text
    rows = client.get(f"{OPS}/payroll/attendance", headers=admin_headers, params={"start": "2026-11-28", "end": "2026-11-30"}).json()
    assert {r["work_date"]: r["hours"] for r in rows} == {"2026-11-28": 10.0, "2026-11-29": 8.0}


def test_existing_records_survive_the_upgrade_shape(db, client, admin_headers, device):
    """Shifts written straight into the table (as the upgrade leaves them) show with hours and status."""
    from app.models import AttendanceRecord, BiometricUser

    user = BiometricUser(device_id=device["id"], device_uid=3, name="Hari", on_device=True)
    db.add(user)
    db.flush()
    cin = datetime(2026, 11, 20, 3, 15, tzinfo=UTC)
    db.add(AttendanceRecord(user_id=user.id, day=cin.astimezone(settings.tz).date(), check_in=cin, check_out=cin + timedelta(hours=8)))
    db.commit()
    assert shifts(client, admin_headers) == [("2026-11-20", "11-20 09:00", "11-20 17:00", 8.0, "complete")]
