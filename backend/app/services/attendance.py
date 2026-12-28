"""Attendance for a hotel that works around the clock: scans pair in order into shifts.

The rules, per person:
  - Scans pair in order: the first is a check-in, the next a check-out, the next a check-in again, and so on.
    The time of day does not matter, so a night shift (22:00 to 06:00) is one shift. A shift belongs to the day
    it started.
  - A scan within `attendance_double_tap_minutes` of the one before is a double tap and counts for nothing.
  - Safety limit: a scan `attendance_max_shift_hours` or more after a check-in cannot be its check-out (no shift
    is that long). The person forgot to check out: that shift is marked "missed check-out", and this scan starts
    a new shift. Without this, one forgotten check-out would turn every later scan the wrong way round.

Every scan is stored (AttendanceScan) and the shifts are worked out from the stored scans. So scans that arrive late
or twice (devices resend their log, or upload it after being offline) still land in the right place, and an admin
can fix a day by adding a scan someone forgot or setting a wrong one aside: the shifts are simply worked out again.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import AttendanceRecord, AttendanceScan, BiometricUser


def max_shift() -> timedelta:
    return timedelta(hours=settings.attendance_max_shift_hours)


def double_tap() -> timedelta:
    return timedelta(minutes=settings.attendance_double_tap_minutes)


def local_to_utc(naive: datetime) -> datetime:
    """Devices keep the hotel's local time, without a time zone."""
    return naive.replace(tzinfo=settings.tz).astimezone(UTC)


# A device whose battery died starts again in 2000, and a clock can be set wrong. Scans like that are stored but set
# aside (ignored), because a check-in in the future or long ago would only spoil the shifts. A clock a little fast is fine.
EARLIEST = datetime(2020, 1, 1, tzinfo=UTC)
CLOCK_AHEAD = timedelta(hours=1)


def plausible(at: datetime) -> bool:
    return EARLIEST <= at <= datetime.now(UTC) + CLOCK_AHEAD


async def lock_person(db: AsyncSession, user_id: int) -> None:
    """One change to a person's shifts at a time (until commit). Working them out deletes and writes rows, so a scan
    arriving while an admin fixes the same person's day would otherwise leave every shift twice."""
    await db.execute(select(BiometricUser.id).where(BiometricUser.id == user_id).with_for_update())


def local_day(moment: datetime):
    return moment.astimezone(settings.tz).date()


@dataclass
class Shift:
    check_in: datetime
    check_out: datetime | None = None
    missed_checkout: bool = False


def pair(times: Iterable[datetime]) -> list[Shift]:
    """The rules above, on one person's scan times (any order)."""
    shifts: list[Shift] = []
    current: Shift | None = None  # the shift waiting for its check-out
    last: datetime | None = None
    for at in sorted(times):
        if last is not None and at - last < double_tap():
            continue
        last = at
        if current is None:
            current = Shift(check_in=at)
            shifts.append(current)
        elif at - current.check_in < max_shift():
            current.check_out = at
            current = None
        else:
            current.missed_checkout = True
            current = Shift(check_in=at)
            shifts.append(current)
    return shifts


def status(record: AttendanceRecord, now: datetime | None = None) -> str:
    """complete, working (checked in, still in time to check out), or missed_checkout."""
    if record.check_out is not None:
        return "complete"
    now = now or datetime.now(UTC)
    if record.missed_checkout or now - record.check_in >= max_shift():
        return "missed_checkout"
    return "working"


def hours(record: AttendanceRecord) -> float | None:
    if record.check_out is None:
        return None
    return round((record.check_out - record.check_in).total_seconds() / 3600, 2)


async def rebuild(db: AsyncSession, user_id: int, since: datetime) -> list[AttendanceRecord]:
    """Work out again the person's shifts from `since` on (the time of the earliest scan that changed).

    Shifts that started before the shift `since` falls in cannot change, so it starts from the last shift that began
    at or before `since`: its check-in starts a fresh pairing, exactly as it did the first time.
    """
    anchor = await db.scalar(
        select(AttendanceRecord.check_in)
        .where(AttendanceRecord.user_id == user_id, AttendanceRecord.check_in <= since)
        .order_by(AttendanceRecord.check_in.desc())
        .limit(1)
    )
    old = delete(AttendanceRecord).where(AttendanceRecord.user_id == user_id)
    scans = select(AttendanceScan.at, AttendanceScan.source).where(AttendanceScan.user_id == user_id, AttendanceScan.ignored.is_(False))
    if anchor is not None:
        old = old.where(AttendanceRecord.check_in >= anchor)
        scans = scans.where(AttendanceScan.at >= anchor)
    await db.execute(old)
    rows = (await db.execute(scans)).all()
    sources = {at: source for at, source in rows}
    records = []
    for shift in pair(sources):
        manual = sources[shift.check_in] == "manual" or (shift.check_out is not None and sources[shift.check_out] == "manual")
        record = AttendanceRecord(
            user_id=user_id, day=local_day(shift.check_in), check_in=shift.check_in, check_out=shift.check_out,
            missed_checkout=shift.missed_checkout, source="manual" if manual else "device",
        )
        db.add(record)
        records.append(record)
    await db.flush()
    return records


async def record_scans(db: AsyncSession, user: BiometricUser, local_times: Iterable[datetime]) -> int:
    """Store a person's scans from a device (local times) and update their shifts.

    Returns how many of the new scans count (as a check-in or a check-out). Scans already stored change nothing.
    """
    times = sorted({local_to_utc(t.replace(microsecond=0)) for t in local_times})
    if not times:
        return 0
    await lock_person(db, user.id)
    known = set((await db.scalars(
        select(AttendanceScan.at).where(AttendanceScan.user_id == user.id, AttendanceScan.at >= times[0], AttendanceScan.at <= times[-1])
    )).all())
    new = [t for t in times if t not in known]
    if not new:
        return 0
    for at in new:
        db.add(AttendanceScan(user_id=user.id, at=at, source="device", ignored=not plausible(at)))
    await db.flush()
    new = [t for t in new if plausible(t)]
    if not new:
        return 0
    records = await rebuild(db, user.id, new[0])
    used = {r.check_in for r in records} | {r.check_out for r in records if r.check_out is not None}
    return sum(1 for t in new if t in used)
