"""The ZKTeco gateway itself, with pyzk's connection replaced by an in-memory one that keeps slots like a real device."""

import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest
import zk

from app.services.biometric import DeviceError, NumberTaken, ZKGateway

DEVICE = SimpleNamespace(id=1, ip_address="10.0.0.5", port=4370)


class FakeConn:
    encoding = "UTF-8"
    user_packet_size = 72

    def __init__(self, users, logs=(), templates=()):
        self.slots = {u.uid: u for u in users}
        self.logs = list(logs)
        self.templates = list(templates)  # (slot, finger index, valid, bytes)
        self.disconnected = False

    def get_templates(self):
        return [SimpleNamespace(uid=t[0], fid=t[1], valid=t[2], template=t[3]) for t in self.templates]

    def save_user_template(self, person, fingers):
        assert self.slots.get(person.uid) is not None and fingers
        self.templates += [(person.uid, f.fid, f.valid, f.template) for f in fingers]

    def _ZK__send_command(self, command, record, size):
        """The raw user write: decode the record the way the device would."""
        from struct import unpack

        from zk import const

        assert command == const.CMD_USER_WRQ
        slot, privilege, password, name, card, group_id, user_id = unpack("HB8s24s4sx7sx24s", record)
        strip = lambda b: b.split(b"\x00")[0].decode()
        self.slots[slot] = user(slot, strip(user_id), strip(name), privilege, strip(password), unpack("<I", card)[0])
        return {"status": True}

    def refresh_data(self):
        pass

    def get_users(self):
        return list(self.slots.values())

    def set_user(self, uid, name="", privilege=0, password="", group_id="", user_id="", card=0):
        self.slots[uid] = user(uid, user_id, name, privilege, password, card)

    def delete_user(self, uid=0, user_id=""):
        for slot, u in list(self.slots.items()):
            if u.user_id == user_id:
                del self.slots[slot]
                self.templates = [t for t in self.templates if t[0] != slot]  # the device drops their fingerprints too

    def get_attendance(self):
        return self.logs

    def get_device_name(self):
        return "K40 Pro"

    def get_serialnumber(self):
        return "ABC123"

    def disconnect(self):
        self.disconnected = True


def user(uid, user_id, name, privilege=0, password="", card=0):
    return SimpleNamespace(uid=uid, user_id=str(user_id), name=name, privilege=privilege, password=password, group_id="", card=card)


@pytest.fixture
def conn(monkeypatch):
    # Slot 1 holds person 107 (an admin with a PIN and card), slot 2 holds person 3. Slot numbers do not match person numbers.
    c = FakeConn([user(1, 107, "Dipendra", privilege=14, password="1234", card=555), user(2, 3, "Ram")],
                 templates=[(1, 6, 1, b"dipendra-6"), (2, 6, 1, b"ram-6"), (2, 5, 1, b"ram-5")],
                 logs=[SimpleNamespace(user_id="107", timestamp=datetime(2026, 12, 20, 9, 0)), SimpleNamespace(user_id="abc", timestamp=datetime(2026, 12, 20, 9, 1))])
    def make(*a, **k):
        assert k.get("ommit_ping") is True  # server images have no `ping` command
        return SimpleNamespace(connect=lambda: c)

    monkeypatch.setattr(zk, "ZK", make)
    return c


def run(coro):
    return asyncio.run(coro)


def test_reads_users_scans_and_info(conn):
    gw = ZKGateway()
    assert {(u.uid, u.name) for u in run(gw.list_users(DEVICE))} == {(107, "Dipendra"), (3, "Ram")}
    assert [(s.uid, s.at.hour) for s in run(gw.scans(DEVICE))] == [(107, 9)]  # the non-numeric id is skipped
    assert run(gw.info(DEVICE)) == "K40 Pro, serial ABC123"
    assert conn.disconnected


def test_new_person_never_overwrites_someone_elses_slot(conn):
    run(ZKGateway().set_user(DEVICE, 1, "New person", new=True))  # slot 1 belongs to person 107
    assert conn.slots[1].user_id == "107" and conn.slots[1].name == "Dipendra"
    placed = [u for u in conn.slots.values() if u.user_id == "1"]
    assert len(placed) == 1 and placed[0].name == "New person" and placed[0].uid not in (1, 2)


def test_new_person_with_a_number_already_on_the_device_is_refused(conn):
    with pytest.raises(NumberTaken):
        run(ZKGateway().set_user(DEVICE, 107, "Someone else", new=True))
    assert conn.slots[1].name == "Dipendra"


def test_rename_keeps_slot_rights_pin_and_card(conn):
    run(ZKGateway().set_user(DEVICE, 107, "Dipendra Thapa"))
    u = conn.slots[1]
    assert (u.user_id, u.name, u.privilege, u.password, u.card) == ("107", "Dipendra Thapa", 14, "1234", 555)
    assert len(conn.slots) == 2


def test_writing_a_person_clears_a_leftover_disabled_mark(conn):
    conn.slots[1].privilege = 15  # admin (14) marked disabled (1)
    gw = ZKGateway()
    assert {d.uid: d.marked for d in run(gw.list_users(DEVICE))} == {107: True, 3: False}
    run(gw.set_user(DEVICE, 107, "Dipendra"))
    assert conn.slots[1].privilege == 14 and conn.slots[1].password == "1234"


def test_delete_by_person_number(conn):
    run(ZKGateway().delete_user(DEVICE, 3))
    assert {u.user_id for u in conn.slots.values()} == {"107"}


def test_unreachable_device_becomes_device_error(monkeypatch):
    def refuse():
        raise OSError("timed out")

    monkeypatch.setattr(zk, "ZK", lambda *a, **k: SimpleNamespace(connect=refuse))
    with pytest.raises(DeviceError, match="10.0.0.5:4370"):
        run(ZKGateway().list_users(DEVICE))
