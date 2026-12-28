"""Push mode (ZKTeco ADMS, called "Cloud Server" on the device): the device connects to the website.

The device is set up with the website's address. It then:
  GET  /iclock/cdata?SN=..           asks for its settings (we answer with OPTIONS below)
  POST /iclock/cdata?SN=..&table=..  uploads scans (ATTLOG) and people enrolled on it (OPERLOG, USER lines)
  GET  /iclock/getrequest?SN=..      asks every few seconds whether there is anything to do
  POST /iclock/devicecmd?SN=..       reports how the commands we handed it went

So the website never has to reach the device: this works from any network, behind any router.
The device is known only by its serial number, which an admin enters when adding the device.
"""

import logging
import re
from datetime import datetime, timedelta
from urllib.parse import parse_qs

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BiometricCommand, BiometricDevice, BiometricUser
from app.services.attendance import CLOCK_AHEAD, local_to_utc, record_scans
from app.services.biometric import DELETE_COMMAND, _now, deletions, scans_of_this_person, valid_uid

log = logging.getLogger(__name__)

# A push device asks for work every few seconds; without news for this long it counts as offline.
ONLINE_WINDOW = timedelta(minutes=3)
# Don't write "last seen" to the database on every request the device makes.
SEEN_EVERY = timedelta(seconds=30)
# A command handed over without an answer is handed over again after this long.
RESEND_AFTER = timedelta(minutes=5)
COMMANDS_PER_REQUEST = 10
SERIAL = re.compile(r"^[A-Za-z0-9_-]{1,50}$")
TIME_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M")
USER_UPDATE = re.compile(r"^DATA UPDATE USERINFO PIN=(\d+)\b")
USER_COMMAND = re.compile(r"^DATA (?:UPDATE|DELETE) USERINFO PIN=(\d+)\b")
CLOCK_WARNING = "The device's clock is ahead. Set its date and time; scans from the future are kept but do not count."


def normalize_serial(value: str) -> str:
    return value.strip().upper()


def options(serial: str) -> str:
    """The settings handed to the device when it starts. Stamps of 0 make it upload everything it has not sent yet
    (repeats are harmless: a scan we already have changes nothing). Realtime=1 sends each scan as it happens."""
    return "\n".join([
        f"GET OPTION FROM: {serial}",
        "ATTLOGStamp=0",
        "OPERLOGStamp=0",
        "ATTPHOTOStamp=0",
        "ErrorDelay=30",
        "Delay=10",
        "TransTimes=00:00;14:05",
        "TransInterval=1",
        "TransFlag=TransData AttLog OpLog EnrollUser ChgUser",
        "Realtime=1",
        "Encrypt=None",
    ]) + "\n"


# ----- Device state -------------------------------------------------------------------------------------------------


def effective_status(device: BiometricDevice) -> str:
    """For a push device, online means it has been in touch lately."""
    if device.mode != "push":
        return device.status
    if device.last_seen_at is None:
        return "unknown"
    return "online" if _now() - device.last_seen_at <= ONLINE_WINDOW else "offline"


async def find_device(db: AsyncSession, serial: str | None) -> BiometricDevice | None:
    """The active push device with this serial number, or None (unknown serials are logged, so an admin can find them)."""
    if not serial or not SERIAL.match(serial.strip()):
        return None
    serial = normalize_serial(serial)
    device = await db.scalar(select(BiometricDevice).where(BiometricDevice.serial_number == serial, BiometricDevice.mode == "push"))
    if device is None:
        log.warning("A biometric device with serial %s connected, but no push device has that serial number", serial)
        return None
    return device if device.is_active else None


def seen(device: BiometricDevice) -> bool:
    """Note that the device is in touch. Returns True if something changed that needs saving."""
    now = _now()
    if device.last_seen_at is not None and now - device.last_seen_at < SEEN_EVERY and device.status == "online":
        return False
    device.status, device.last_seen_at = "online", now
    return True


# ----- Data the device uploads --------------------------------------------------------------------------------------


def _fields(text: str) -> dict[str, str]:
    """'PIN=1\tName=Ram\tPri=0' -> {'PIN': '1', 'Name': 'Ram', 'Pri': '0'}"""
    out = {}
    for part in text.split("\t"):
        key, sep, value = part.partition("=")
        if sep:
            out[key.strip()] = value.strip()
    return out


def _number(text: str) -> int | None:
    """A plain number, or None. Damaged data must never raise: after an error the device repeats the same upload for ever."""
    text = text.strip()
    return int(text) if text.isascii() and text.isdigit() and len(text) <= 9 else None


def parse_scans(body: str) -> list[tuple[int, datetime]]:
    """ATTLOG lines: PIN <tab> 2026-12-26 09:01:02 <tab> status <tab> verify ... (time is the device's local time)."""
    scans = []
    for line in body.removeprefix("\ufeff").splitlines():
        parts = line.split("\t")
        uid = _number(parts[0])
        if len(parts) < 2 or uid is None or not valid_uid(uid):
            continue
        for fmt in TIME_FORMATS:
            try:
                at = datetime.strptime(parts[1].strip(), fmt)
            except ValueError:
                continue
            if at.year >= 2000:  # the devices' calendar starts in 2000; anything before is damaged data
                scans.append((uid, at))
            break
    return scans


def parse_users(body: str) -> list[tuple[int, str]]:
    """People in an OPERLOG or USERINFO upload: 'USER PIN=1\tName=Ram\t...' (or the same without 'USER ')."""
    users = []
    for line in body.removeprefix("\ufeff").splitlines():
        line = line.strip()
        if line.startswith("USER "):
            line = line[5:]
        elif not line.startswith("PIN="):
            continue  # fingerprints (FP ...), operation log (OPLOG ...) and the like
        fields = _fields(line)
        pin = _number(fields.get("PIN", ""))
        if pin is not None and valid_uid(pin):
            users.append((pin, fields.get("Name", "")))
    return users


async def _users_by_uid(db: AsyncSession, device: BiometricDevice) -> dict[int, BiometricUser]:
    return {u.device_uid: u for u in (await db.scalars(select(BiometricUser).where(BiometricUser.device_id == device.id))).all()}


def _new_user(db: AsyncSession, device: BiometricDevice, uid: int, name: str) -> BiometricUser:
    user = BiometricUser(device_id=device.id, device_uid=uid, name=(name.strip() or f"Device user {uid}")[:100], on_device=True)
    db.add(user)
    return user


async def _lock_device(db: AsyncSession, device: BiometricDevice) -> None:
    """One upload of a device at a time (until commit): a repeated upload must not add the same person or scan twice."""
    await db.execute(select(BiometricDevice.id).where(BiometricDevice.id == device.id).with_for_update())


async def save_users(db: AsyncSession, device: BiometricDevice, found: list[tuple[int, str]]) -> int:
    """People enrolled on the device itself. New ones are added; the website keeps its own names for the others."""
    await _lock_device(db, device)
    mine = await _users_by_uid(db, device)
    gone = await deletions(db, device.id)
    added = 0
    for uid, name in found:
        user = mine.get(uid)
        if user is None:
            if uid in gone and gone[uid][1]:
                continue  # deleted here; the device just has not removed them yet
            mine[uid] = _new_user(db, device, uid, name)
            added += 1
        elif not user.on_device:
            user.on_device = True
    await db.flush()
    return added


async def save_scans(db: AsyncSession, device: BiometricDevice, scans: list[tuple[int, datetime]]) -> int:
    """Scans -> attendance (shifts). A scan by a number we do not know yet adds that person, so no scan is lost."""
    await _lock_device(db, device)
    mine = await _users_by_uid(db, device)
    gone = await deletions(db, device.id)
    by_person: dict[int, list[datetime]] = {}
    for uid, at in scans:
        by_person.setdefault(uid, []).append(at)
    if any(local_to_utc(at) > _now() + CLOCK_AHEAD for _, at in scans):
        device.last_error = CLOCK_WARNING
    elif scans and device.last_error == CLOCK_WARNING:
        device.last_error = ""
    changed = 0
    for uid, times in sorted(by_person.items()):
        times = scans_of_this_person(times, gone.get(uid))
        user = mine.get(uid)
        if not times or (user is None and uid in gone and gone[uid][1]):
            continue
        if user is None:
            user = mine[uid] = _new_user(db, device, uid, "")
            await db.flush()
        changed += await record_scans(db, user, times)
    return changed


# ----- Commands for the device --------------------------------------------------------------------------------------


def _clean(value: str) -> str:
    """Tabs and line breaks separate fields and commands, so they cannot be part of a value."""
    return re.sub(r"[\t\r\n]+", " ", value).strip()


def set_user_command(uid: int, name: str, new: bool) -> str:
    if new:
        # A new person: ordinary rights (Pri=0), no PIN or card. They enroll their finger on the device.
        return f"DATA UPDATE USERINFO PIN={uid}\tName={_clean(name)[:24]}\tPri=0\tPasswd=\tCard=\tGrp=1"
    # Only the name: rights, PIN and card set on the device itself stay as they are.
    return f"DATA UPDATE USERINFO PIN={uid}\tName={_clean(name)[:24]}"


def delete_user_command(uid: int) -> str:
    return f"{DELETE_COMMAND}{uid}"


def queue(db: AsyncSession, device: BiometricDevice, command: str) -> None:
    db.add(BiometricCommand(device_id=device.id, command=command, status="pending"))


async def pending_count(db: AsyncSession, device_id: int) -> int:
    rows = await db.scalars(
        select(BiometricCommand.id).where(BiometricCommand.device_id == device_id, BiometricCommand.status.in_(("pending", "sent")))
    )
    return len(rows.all())


async def next_commands(db: AsyncSession, device: BiometricDevice) -> list[BiometricCommand]:
    """Hand over what is waiting (and what was handed over long ago without an answer). The caller commits."""
    stale = _now() - RESEND_AFTER
    rows = (await db.scalars(
        select(BiometricCommand)
        .where(
            BiometricCommand.device_id == device.id,
            or_(BiometricCommand.status == "pending", (BiometricCommand.status == "sent") & (BiometricCommand.sent_at < stale)),
        )
        .order_by(BiometricCommand.id)
        .limit(COMMANDS_PER_REQUEST)
    )).all()
    now = _now()
    for row in rows:
        row.status, row.sent_at = "sent", now
    return list(rows)


def format_commands(rows: list[BiometricCommand]) -> str:
    return "".join(f"C:{row.id}:{row.command}\n" for row in rows) if rows else "OK"


async def _settle_earlier(db: AsyncSession, row: BiometricCommand) -> None:
    """The device works in order, so an answer means everything handed over before it for the same person was carried
    out too, even if that answer got lost. Repeating it later would undo this one (delete a new person, say)."""
    person = USER_COMMAND.match(row.command)
    if person is None:
        return
    earlier = await db.scalars(select(BiometricCommand).where(
        BiometricCommand.device_id == row.device_id, BiometricCommand.id < row.id, BiometricCommand.status == "sent"))
    for other in earlier:
        match = USER_COMMAND.match(other.command)
        if match and match[1] == person[1]:
            other.status, other.done_at = "done", row.done_at


async def save_results(db: AsyncSession, device: BiometricDevice, body: str) -> None:
    """The device's answers, one per line: ID=12&Return=0&CMD=DATA"""
    for line in body.splitlines():
        fields = {k: v[0] for k, v in parse_qs(line.strip()).items() if v}
        command_id = _number(fields.get("ID", ""))
        if command_id is None:
            continue
        row = await db.get(BiometricCommand, command_id)
        if row is None or row.device_id != device.id:
            continue
        try:
            code = int(fields.get("Return", "0"))
        except ValueError:
            code = -1
        row.return_code, row.done_at = code, _now()
        row.status = "done" if code >= 0 else "failed"
        await _settle_earlier(db, row)
        if code < 0:
            device.last_error = f"The device refused a change (code {code}): {row.command.split(chr(9))[0][:200]}"
            continue
        match = USER_UPDATE.match(row.command)
        if match:
            user = await db.scalar(select(BiometricUser).where(BiometricUser.device_id == device.id, BiometricUser.device_uid == int(match[1])))
            if user is not None:
                user.on_device = True
