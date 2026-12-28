"""Biometric devices: talking to the terminal, and keeping it in step with the database.

The device library (pyzk) is blocking, so every call runs in a worker thread. Routes get the
device through `get_gateway`, which tests replace with a fake that needs no hardware.
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.database import engine
from app.models import BiometricCommand, BiometricDevice, BiometricUser
from app.models.biometric import MAX_DEVICE_UID
from app.services import live
from app.services.attendance import local_to_utc, record_scans

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 8
# Bit 0 of a ZKTeco user's privilege byte. Older versions of this website set it to "switch people off"; the K40 Pro
# (firmware Ver 6.60) reads it as a privileged user and then locks its menu behind "Please verify". It is cleared
# whenever we write a person, and every sync clears it where it is left over.
DISABLED_BIT = 1


class DeviceError(Exception):
    """The device could not be reached, or refused what we asked."""


class NumberTaken(Exception):
    """A new person was to get a number that someone on the device already has."""


@dataclass(frozen=True)
class DeviceUser:
    uid: int
    name: str
    marked: bool = False  # True = still carries the DISABLED_BIT (to be cleared)


@dataclass(frozen=True)
class DeviceScan:
    uid: int
    at: datetime  # naive, in the hotel's local time (that is how the device keeps time)


class DeviceGateway:
    """What the rest of the app needs from a device."""

    async def info(self, device: BiometricDevice) -> str: ...
    async def list_users(self, device: BiometricDevice) -> list[DeviceUser]: ...
    async def set_user(self, device: BiometricDevice, uid: int, name: str, new: bool = False) -> None:
        """Create or update the person with this number. new=True: raise NumberTaken if the number is already on the device."""
    async def delete_user(self, device: BiometricDevice, uid: int) -> None:
        """Remove the person, and with them their fingerprints, from the device."""
    async def scans(self, device: BiometricDevice) -> list[DeviceScan]: ...


class ZKGateway(DeviceGateway):
    """ZKTeco terminals over TCP (port 4370 by default)."""

    @staticmethod
    def _run(device: BiometricDevice, work):
        from zk import ZK  # imported here so the rest of the app works without the library

        def call():
            conn = None
            try:
                # ommit_ping: pyzk would otherwise shell out to `ping`, which slim server images (our Docker one) do not have.
                # The TCP connect below already tells us whether the device is there.
                conn = ZK(device.ip_address, port=device.port, timeout=TIMEOUT_SECONDS, ommit_ping=True).connect()
                return work(conn)
            except NumberTaken:
                raise
            except Exception as exc:
                log.warning("Device %s (%s:%s) failed: %s", device.id, device.ip_address, device.port, exc)
                raise DeviceError(f"Could not reach the device at {device.ip_address}:{device.port}.") from exc
            finally:
                if conn is not None:
                    try:
                        conn.disconnect()
                    except Exception:
                        pass

        return run_in_threadpool(call)

    async def info(self, device):
        def work(conn):
            return f"{conn.get_device_name() or 'ZKTeco device'}, serial {conn.get_serialnumber() or 'unknown'}"

        return await self._run(device, work)

    async def list_users(self, device):
        def work(conn):
            return [
                DeviceUser(int(u.user_id), u.name or "", marked=bool(u.privilege & DISABLED_BIT))
                for u in conn.get_users() if str(u.user_id).isascii() and str(u.user_id).isdigit()
            ]

        return await self._run(device, work)

    @staticmethod
    def _write_user(conn, slot: int, privilege: int, password: str, name: str, card: int, group_id: str, user_id: str) -> None:
        """Write one user record. pyzk's own set_user refuses any privilege but 0 and 14, so it cannot write the
        "disabled" bit; this sends the same command with the same record layout pyzk uses."""
        from struct import pack

        from zk import const
        from zk.exception import ZKErrorResponse

        enc = conn.encoding
        if conn.user_packet_size == 28:  # older firmware
            record = pack("HB5s8sIxBHI", slot, privilege, password.encode(enc, errors="ignore"), name.encode(enc, errors="ignore"),
                          int(card), int(group_id or 0), 0, int(user_id))
        else:
            record = pack("HB8s24s4sx7sx24s", slot, privilege, password.encode(enc, errors="ignore"),
                          name.encode(enc, errors="ignore").ljust(24, b"\x00")[:24], pack("<I", int(card)),
                          (group_id or "").encode(), user_id.encode())
        if not conn._ZK__send_command(const.CMD_USER_WRQ, record, 1024).get("status"):
            raise ZKErrorResponse("Can't set user")
        conn.refresh_data()

    async def set_user(self, device, uid, name, new=False):
        def work(conn):
            # The device keeps each person in a numbered slot that need not match their user number,
            # so find the slot by user number, and never write into a slot that belongs to someone else.
            users = conn.get_users()
            existing = next((u for u in users if str(u.user_id) == str(uid)), None)
            if existing is not None:
                if new:
                    raise NumberTaken(uid)
                # Keep what was set on the device itself (admin rights, PIN, card); only the name changes.
                slot = existing.uid
                self._write_user(conn, slot, existing.privilege & ~DISABLED_BIT, existing.password or "", name[:24], existing.card or 0,
                                 str(existing.group_id or ""), str(uid))
            else:
                used = {u.uid for u in users}
                slot = uid if uid not in used else next(n for n in range(1, MAX_DEVICE_UID + 1) if n not in used)
                self._write_user(conn, slot, 0, "", name[:24], 0, "", str(uid))

        await self._run(device, work)

    async def delete_user(self, device, uid):
        await self._run(device, lambda conn: conn.delete_user(user_id=str(uid)))

    async def scans(self, device):
        def work(conn):
            return [DeviceScan(int(a.user_id), a.timestamp) for a in conn.get_attendance() if str(a.user_id).isdigit()]

        return await self._run(device, work)


def get_gateway() -> DeviceGateway:
    return ZKGateway()


# One at a time per device: a sync must not undo an edit in flight, and the terminal handles a single connection well.
# Inside one process an asyncio lock does it. With several web workers (production runs 2), MySQL's GET_LOCK
# makes the workers take turns too.
_locks: dict[int, asyncio.Lock] = {}
LOCK_WAIT_SECONDS = 30


class DeviceBusy(Exception):
    """Another worker kept the device busy for longer than we wait."""


@asynccontextmanager
async def device_lock(device_id: int, wait: bool = True):
    """Hold the device. With wait=False, yields False at once if someone else has it (the background sync skips it then)."""
    local = _locks.setdefault(device_id, asyncio.Lock())
    if not wait and local.locked():
        yield False
        return
    async with local:
        if engine.dialect.name != "mysql":
            yield True
            return
        # MySQL locks are server-wide, so the name includes the database: other sites or test databases
        # on the same server never block us. Names can be 64 characters at most.
        name = f"biometric:{engine.url.database}:{device_id}"[-64:]
        async with engine.connect() as conn:  # the MySQL lock belongs to this connection
            got = await conn.scalar(text("SELECT GET_LOCK(:n, :t)"), {"n": name, "t": LOCK_WAIT_SECONDS if wait else 0})
            if not got:
                if wait:
                    raise DeviceBusy()
                yield False
                return
            try:
                yield True
            finally:
                await conn.scalar(text("SELECT RELEASE_LOCK(:n)"), {"n": name})


DELETE_COMMAND = "DATA DELETE USERINFO PIN="


async def deletions(db: AsyncSession, device_id: int) -> dict[int, tuple[datetime, bool]]:
    """Numbers whose person was deleted here -> (when, whether the device still has to carry it out).

    The device keeps a deleted person's old scans in its log and sends them again when it restarts. They must not bring
    the person back, nor go to the next person who gets that number. The delete commands are the record of this, so
    they are never removed; for a pull device one is stored as already done."""
    rows = (await db.execute(
        select(BiometricCommand.command, BiometricCommand.created_at, BiometricCommand.status)
        .where(BiometricCommand.device_id == device_id, BiometricCommand.command.startswith(DELETE_COMMAND))
        .order_by(BiometricCommand.id)
    )).all()
    return {int(command.removeprefix(DELETE_COMMAND)): (at, state in ("pending", "sent")) for command, at, state in rows}


def scans_of_this_person(times: list[datetime], deleted: tuple[datetime, bool] | None) -> list[datetime]:
    """Leave out scans (local times) made before the number's previous owner was deleted."""
    return times if deleted is None else [t for t in times if local_to_utc(t) > deleted[0]]


def valid_uid(uid: int) -> bool:
    return 1 <= uid <= MAX_DEVICE_UID


def _now() -> datetime:
    return datetime.now(UTC)


def mark_online(device: BiometricDevice) -> None:
    device.status, device.last_seen_at, device.last_error = "online", _now(), ""


async def mark_offline(db: AsyncSession, device: BiometricDevice, error: DeviceError) -> None:
    """Remember that the device did not answer. Saved on its own, because the caller is about to fail."""
    device_id = device.id  # read before the rollback, which expires the object
    await db.rollback()
    row = await db.get(BiometricDevice, device_id)
    if row is not None:
        row.status, row.last_error = "offline", str(error)[:300]
        await db.commit()


async def next_free_uid(db: AsyncSession, device_id: int) -> int | None:
    taken = set((await db.scalars(select(BiometricUser.device_uid).where(BiometricUser.device_id == device_id))).all())
    return next((n for n in range(1, MAX_DEVICE_UID + 1) if n not in taken), None)


async def sync_device(db: AsyncSession, device: BiometricDevice, gateway: DeviceGateway) -> dict:
    """One full pass: device users -> database, database users -> device, scans -> attendance."""
    counts = {"users_from_device": 0, "users_sent_to_device": 0, "attendance_added": 0}
    try:
        on_device = {u.uid: u for u in await gateway.list_users(device) if valid_uid(u.uid)}
        scans = await gateway.scans(device)
        mine = {u.device_uid: u for u in (await db.scalars(select(BiometricUser).where(BiometricUser.device_id == device.id))).all()}

        # 1) people on the device that we do not know yet
        for uid, found in on_device.items():
            known = mine.get(uid)
            if known is None:
                user = BiometricUser(device_id=device.id, device_uid=uid, name=(found.name.strip() or f"Device user {uid}")[:100], on_device=True)
                db.add(user)
                mine[uid] = user
                counts["users_from_device"] += 1
            elif not known.on_device:
                known.on_device = True

        # 2) the website's list is the master list: people missing on the device are sent to it (they then enroll their
        # finger there), and a left-over "disabled" mark from older versions is cleared (it locks the K40 Pro's menu).
        for uid, user in mine.items():
            found = on_device.get(uid)
            if found is None or found.marked:
                await gateway.set_user(device, uid, user.name)
                user.on_device = True
                counts["users_sent_to_device"] += 1
        await db.flush()

        # 3) scans -> attendance (shifts), person by person. The device sends its whole log each time: scans we
        # already have change nothing.
        by_person: dict[int, list[datetime]] = {}
        for scan in scans:
            if scan.uid in mine:
                by_person.setdefault(scan.uid, []).append(scan.at)
        gone = await deletions(db, device.id)
        for uid, times in by_person.items():
            counts["attendance_added"] += await record_scans(db, mine[uid], scans_of_this_person(times, gone.get(uid)))
    except DeviceError as exc:
        await mark_offline(db, device, exc)
        raise
    mark_online(device)
    device.last_sync_at = _now()
    await db.commit()
    return counts


async def poll_forever(session_factory, gateway_factory=get_gateway) -> None:
    """Background loop: sync every enabled device each BIOMETRIC_POLL_SECONDS. Failures are logged and retried."""
    while True:
        try:
            async with session_factory() as db:
                devices = (await db.scalars(select(BiometricDevice).where(BiometricDevice.is_active, BiometricDevice.mode == "pull"))).all()
            for found in devices:
                async with session_factory() as db:
                    device = await db.get(BiometricDevice, found.id)
                    if device is None or not device.is_active or device.mode != "pull":
                        continue
                    async with device_lock(device.id, wait=False) as got:
                        if not got:
                            continue  # another worker is syncing it right now
                        try:
                            counts = await sync_device(db, device, gateway_factory())
                        except DeviceError:
                            continue  # already recorded as offline
                    if any(counts.values()):  # new people or fingerprint scans: open attendance screens show them
                        await live.publish(("biometric", "payroll"))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Biometric sync loop failed")
        await asyncio.sleep(settings.biometric_poll_seconds)
