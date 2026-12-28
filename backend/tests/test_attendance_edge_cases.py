"""Difficult cases for the fingerprint device and the shifts: bad data, wrong clocks, deleted people, lost answers,
corrections after payroll, and random histories checked against the plain rules."""

import random
from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import settings
from app.models import AttendanceRecord, AttendanceScan, BiometricCommand, BiometricUser
from app.services.attendance import pair

BASE = "/api/admin/biometric"
OPS = "/api/admin/pos"
SN = "TEST000000001"


@pytest.fixture
def device(client, admin_headers):
    res = client.post(f"{BASE}/devices", headers=admin_headers, json={"name": "Staff door", "mode": "push", "serial_number": SN})
    assert res.status_code == 201, res.text
    return res.json()


def send(client, body, table="ATTLOG"):
    if isinstance(body, str):
        body = body.encode()
    return client.post("/iclock/cdata", params={"SN": SN, "table": table}, content=body)


def scan(client, *times, pin=7):
    res = send(client, "".join(f"{pin}\t{t}:00\t0\t1\t0\t0\n" for t in times))
    assert res.status_code == 200, res.text


def ask(client):
    """The device asks for work. Returns [(id, command)]."""
    text = client.get("/iclock/getrequest", params={"SN": SN}).text
    return [(int(line.split(":", 2)[1]), line.split(":", 2)[2]) for line in text.splitlines() if line.startswith("C:")]


def answer(client, *ids, code=0):
    res = client.post("/iclock/devicecmd", params={"SN": SN}, content="".join(f"ID={i}&Return={code}&CMD=DATA\n" for i in ids))
    assert res.status_code == 200


def people(client, headers):
    return {u["device_uid"]: u for u in client.get(f"{BASE}/users", headers=headers).json()["items"]}


def shifts(client, headers):
    return client.get(f"{BASE}/attendance", headers=headers, params={"page_size": 100}).json()["items"][::-1]


# ----- Bad data ---------------------------------------------------------------------------------------------------------


def test_damaged_lines_never_block_the_good_ones(client, admin_headers, device):
    """An error answer makes the device send the same upload for ever, so nothing after it would arrive."""
    bad = ["", "garbage", "\t\t\t", "²\t2026-11-03 09:00:00", "٣\t2026-11-03 09:00:00", "9" * 5000 + "\t2026-11-03 09:00:00",
           "-7\t2026-11-03 09:00:00", "0\t2026-11-03 09:00:00", "7\t2026-13-45 99:99:99", "7\t0001-01-01 00:00:00", "7\t",
           "7\t2026-02-30 09:00:00", "\x00\x01\x02", "abc\t2026-11-03 09:00:00"]
    body = "\ufeff7\t2026-11-03 09:00:00\t0\t1\r\n" + "\r\n".join(bad) + "\r\n7\t2026-11-03 17:00:00\t0\t1\r\n"
    assert send(client, body).status_code == 200
    assert send(client, b"\xff\xfe\x80\n").status_code == 200
    assert [(s["user_name"], s["hours"]) for s in shifts(client, admin_headers)] == [("Device user 7", 8.0)]
    for text in ("USER PIN=²\tName=x\n", "USER PIN=" + "9" * 5000 + "\tName=x\n", "USER PIN=\n", "USER\n", "USER PIN=8\tName=" + "न" * 500 + "\n"):
        assert send(client, text, "OPERLOG").status_code == 200
    assert set(people(client, admin_headers)) == {7, 8}
    for text in ("ID=²&Return=0", "ID=" + "9" * 5000 + "&Return=0", "ID=1&Return=x", "&&&=", "ID=99999999999999999999&Return=0"):
        assert client.post("/iclock/devicecmd", params={"SN": SN}, content=text.encode()).status_code == 200


def test_scans_from_a_wrong_clock_are_kept_but_do_not_count(client, admin_headers, device):
    now = datetime.now(settings.tz).replace(tzinfo=None)
    ahead = (now + timedelta(days=3)).strftime("%Y-%m-%d %H:%M")
    scan(client, "2000-01-01 00:10", "2026-11-03 09:00", "2026-11-03 17:00", ahead)
    assert [s["hours"] for s in shifts(client, admin_headers)] == [8.0]
    uid = people(client, admin_headers)[7]["id"]
    day = ahead[:10]
    kept = client.get(f"{BASE}/users/{uid}/scans", headers=admin_headers, params={"date_from": day, "date_to": day}).json()
    assert [s["ignored"] for s in kept] == [True]
    assert "clock" in client.get(f"{BASE}/devices/{device['id']}", headers=admin_headers).json()["last_error"]
    # a clock a few minutes fast is normal and still counts
    scan(client, (now + timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M"))
    assert shifts(client, admin_headers)[-1]["status"] == "working"


@pytest.mark.parametrize("at", ["0001-01-01T00:00", "9999-12-31T23:59", "0001-01-01T00:00:00+14:00", "1990-01-01T10:00"])
def test_impossible_dates_are_refused(client, admin_headers, device, at):
    scan(client, "2026-11-03 09:00")
    uid = people(client, admin_headers)[7]["id"]
    assert client.post(f"{BASE}/users/{uid}/scans", headers=admin_headers, json={"at": at}).status_code == 422
    day = at[:10]
    assert client.get(f"{BASE}/users/{uid}/scans", headers=admin_headers, params={"date_from": day, "date_to": day}).status_code in (200, 422)


# ----- Deleted people, and numbers used again -----------------------------------------------------------------------------


def test_deleted_person_does_not_come_back_when_the_device_resends_its_log(client, admin_headers, device):
    scan(client, "2026-11-03 09:00", "2026-11-03 17:00")
    assert client.delete(f"{BASE}/users/{people(client, admin_headers)[7]['id']}", headers=admin_headers).status_code == 204
    # before the device has carried it out
    scan(client, "2026-11-03 09:00", "2026-11-03 17:00")
    assert send(client, "USER PIN=7\tName=Ram\n", "OPERLOG").status_code == 200
    assert people(client, admin_headers) == {}
    # after it has, and restarted
    work = ask(client)
    assert [c for _, c in work] == ["DATA DELETE USERINFO PIN=7"]
    answer(client, work[0][0])
    scan(client, "2026-11-03 09:00", "2026-11-03 17:00")
    assert people(client, admin_headers) == {} and shifts(client, admin_headers) == []


def test_new_person_with_a_used_number_does_not_get_the_old_persons_scans(client, admin_headers, device):
    scan(client, "2026-11-03 09:00", "2026-11-03 17:00")
    client.delete(f"{BASE}/users/{people(client, admin_headers)[7]['id']}", headers=admin_headers)
    res = client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "device_uid": 7, "name": "New Person"})
    assert res.status_code == 201
    now = datetime.now(settings.tz).replace(tzinfo=None) + timedelta(minutes=2)
    scan(client, "2026-11-03 09:00", "2026-11-03 17:00", now.strftime("%Y-%m-%d %H:%M"))
    assert [(s["user_name"], s["status"]) for s in shifts(client, admin_headers)] == [("New Person", "working")]


def test_delete_while_the_device_is_switched_off_reaches_it_later(client, admin_headers, device):
    scan(client, "2026-11-03 09:00")
    client.patch(f"{BASE}/devices/{device['id']}", headers=admin_headers, json={"is_active": False})
    client.delete(f"{BASE}/users/{people(client, admin_headers)[7]['id']}", headers=admin_headers)
    client.patch(f"{BASE}/devices/{device['id']}", headers=admin_headers, json={"is_active": True})
    assert [c for _, c in ask(client)] == ["DATA DELETE USERINFO PIN=7"]


# ----- Lost answers -------------------------------------------------------------------------------------------------------


def _age_commands(db):
    db.query(BiometricCommand).update({"sent_at": datetime.now(UTC) - timedelta(minutes=30)})
    db.commit()


def test_an_old_delete_is_not_repeated_after_the_number_was_given_to_someone_new(client, admin_headers, device, db):
    scan(client, "2026-11-03 09:00")
    client.delete(f"{BASE}/users/{people(client, admin_headers)[7]['id']}", headers=admin_headers)
    ask(client)  # the delete is handed over, its answer gets lost
    client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "device_uid": 7, "name": "New Person"})
    added = [i for i, c in ask(client) if "UPDATE" in c]
    answer(client, *added)
    _age_commands(db)
    assert ask(client) == []  # repeating the delete now would remove the new person and their finger


def test_an_unanswered_command_is_repeated(client, admin_headers, device, db):
    client.post(f"{BASE}/users", headers=admin_headers, json={"device_id": device["id"], "name": "Hari"})
    first = ask(client)
    assert len(first) == 1 and ask(client) == []
    _age_commands(db)
    assert ask(client) == first
    answer(client, first[0][0])
    _age_commands(db)
    assert ask(client) == [] and people(client, admin_headers)[1]["on_device"] is True


# ----- Payroll --------------------------------------------------------------------------------------------------------------


def _pay(client, headers, start="2026-11-01", end="2026-11-30"):
    res = client.post(f"{OPS}/payroll/attendance/from-biometric", headers=headers, json={"start": start, "end": end})
    assert res.status_code == 200, res.text
    rows = client.get(f"{OPS}/payroll/attendance", headers=headers, params={"start": start, "end": end}).json()
    return {r["work_date"]: r["hours"] for r in rows}


def test_payroll_forgets_a_day_whose_shift_moved_or_went_away(client, admin_headers, device):
    emp = {"code": "E1", "name": "Sita Rai", "monthly_salary": 30000, "biometric_uid": 7, "required_daily_hours": 6}
    assert client.post(f"{OPS}/payroll/employees", headers=admin_headers, json=emp).status_code == 200
    # the device was offline for the evening check-in, so the morning looked like the start of a shift
    scan(client, "2026-11-04 06:00", "2026-11-04 14:00", "2026-11-10 09:00", "2026-11-10 17:00")
    assert _pay(client, admin_headers) == {"2026-11-04": 8.0, "2026-11-10": 8.0}
    scan(client, "2026-11-03 22:00")  # it arrives late: the night shift belongs to the 3rd, the 14:00 scan is alone
    assert _pay(client, admin_headers) == {"2026-11-03": 8.0, "2026-11-04": 0.0, "2026-11-10": 8.0}
    # the admin sets both scans of the 10th aside: that day is not paid any more
    uid = people(client, admin_headers)[7]["id"]
    for s in client.get(f"{BASE}/users/{uid}/scans", headers=admin_headers, params={"date_from": "2026-11-10", "date_to": "2026-11-10"}).json():
        client.patch(f"{BASE}/scans/{s['id']}", headers=admin_headers, json={"ignored": True})
    assert _pay(client, admin_headers) == {"2026-11-03": 8.0, "2026-11-04": 0.0}


# ----- Shifts around month and year ends, and at the limits --------------------------------------------------------------------


def test_shift_over_new_year_and_leap_day(client, admin_headers, device):
    scan(client, "2025-12-31 22:00", "2026-01-01 06:00", pin=1)
    scan(client, "2024-02-28 22:00", "2024-02-29 06:00", "2024-02-29 22:00", "2024-03-01 06:00", pin=2)
    got = [(s["day"], s["hours"]) for s in shifts(client, admin_headers)]
    assert got == [("2024-02-28", 8.0), ("2024-02-29", 8.0), ("2025-12-31", 8.0)]


@pytest.mark.parametrize(("minutes", "count"), [(4, 0), (5, 1)])
def test_double_tap_limit(client, admin_headers, device, minutes, count):
    start = datetime(2026, 11, 3, 9, 0)
    scan(client, "2026-11-03 09:00", (start + timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M"))
    assert sum(s["check_out"] is not None for s in shifts(client, admin_headers)) == count


def test_two_people_do_not_mix(client, admin_headers, device):
    body = "1\t2026-11-03 09:00:00\t0\n2\t2026-11-03 09:00:00\t0\n2\t2026-11-03 13:00:00\t0\n1\t2026-11-03 17:00:00\t0\n"
    assert send(client, body).text == "OK: 4"
    assert {s["user_name"]: s["hours"] for s in shifts(client, admin_headers)} == {"Device user 1": 8.0, "Device user 2": 4.0}


def test_one_forgotten_check_in_does_not_spoil_the_following_days(client, admin_headers, device):
    """In 08:58, out 17:05. Without the check-in of the 3rd, its 17:05 scan must not pair with the next morning."""
    scan(client, "2026-11-02 08:58", "2026-11-02 17:05", "2026-11-03 17:05", "2026-11-04 08:58", "2026-11-04 17:05", "2026-11-05 08:58", "2026-11-05 17:05")
    assert [(s["day"][-2:], s["hours"], s["status"]) for s in shifts(client, admin_headers)] == [
        ("02", 8.12, "complete"), ("03", None, "missed_checkout"), ("04", 8.12, "complete"), ("05", 8.12, "complete")]


# ----- Random histories --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(12))
def test_any_order_of_arrival_and_fixes_gives_the_same_shifts(client, admin_headers, device, db, seed):
    """Scans arrive in random order and batches, some twice, while an admin sets scans aside and brings them back.
    After every step the stored shifts must be exactly what the rules give for the scans that count."""
    rnd = random.Random(seed)
    at, times = datetime(2026, 10, 1, 6, 0), []
    for _ in range(24):
        at += timedelta(minutes=rnd.choice([1, 3, 5, 6, 30, 240, 480, 600, 839, 840, 841, 1440, 3000]))
        times.append(at.strftime("%Y-%m-%d %H:%M"))
    rnd.shuffle(times)
    while times:
        batch = [times.pop() for _ in range(min(len(times), rnd.randint(1, 5)))]
        scan(client, *batch, *rnd.sample(batch, rnd.randint(0, 1)))
        db.expire_all()
        rows = db.query(AttendanceScan).all()
        if rnd.random() < 0.7:
            pick = rnd.choice(rows)
            res = client.patch(f"{BASE}/scans/{pick.id}", headers=admin_headers, json={"ignored": not pick.ignored})
            assert res.status_code == 200
        db.expire_all()
        want = [(s.check_in, s.check_out) for s in pair(r.at for r in db.query(AttendanceScan).filter(AttendanceScan.ignored.is_(False)))]
        got = [(r.check_in, r.check_out) for r in db.query(AttendanceRecord).order_by(AttendanceRecord.check_in)]
        assert got == want
    assert db.query(BiometricUser).count() == 1
