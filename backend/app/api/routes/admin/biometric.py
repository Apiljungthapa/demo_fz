from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, page_params, pages_for, require
from app.core.config import settings
from app.models import AttendanceRecord, AttendanceScan, BiometricCommand, BiometricDevice, BiometricUser
from app.schemas.biometric import (
    AttendanceOut, AttendancePage, DeviceCheck, DeviceIn, DeviceOut, DeviceUpdate, ScanIn, ScanOut, ScanUpdate, SyncResult, UserIn,
    UserOut, UserPage, UserUpdate,
)
from app.services import attendance
from app.services.biometric import (
    DeviceError, DeviceGateway, NumberTaken, _now, device_lock, get_gateway, mark_offline, mark_online, next_free_uid, sync_device,
)
from app.services import biometric_push as push

# Only accounts with Biometric ticked can manage the biometric system (others get a 403).
router = APIRouter(prefix="/biometric", tags=["admin: biometric"], dependencies=[Depends(require("biometric"))])

MAX_DEVICES = 20
Gateway = Annotated[DeviceGateway, Depends(get_gateway)]


def _bad_gateway(error: DeviceError) -> HTTPException:
    return HTTPException(status.HTTP_502_BAD_GATEWAY, detail=f"{error} Nothing was changed.")


async def _device(db: DB, device_id: int) -> BiometricDevice:
    device = await db.get(BiometricDevice, device_id)
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Device not found.")
    return device


async def _user(db: DB, user_id: int) -> BiometricUser:
    user = await db.get(BiometricUser, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user


async def _device_out(db: DB, device: BiometricDevice) -> DeviceOut:
    out = DeviceOut.model_validate(device)
    out.status = push.effective_status(device)
    out.user_count = await db.scalar(select(func.count()).select_from(BiometricUser).where(BiometricUser.device_id == device.id)) or 0
    if device.mode == "push":
        out.pending_commands = await push.pending_count(db, device.id)
    return out


DUPLICATE = "A device with this address and port, or this serial number, already exists."


def _user_out(user: BiometricUser, device_name: str) -> UserOut:
    out = UserOut.model_validate(user)
    out.device_name = device_name
    return out


# ----- Devices ------------------------------------------------------------------------------------------------------


@router.get("/devices", response_model=list[DeviceOut])
async def list_devices(db: DB):
    counts = dict((await db.execute(select(BiometricUser.device_id, func.count()).group_by(BiometricUser.device_id))).all())
    waiting = dict((await db.execute(
        select(BiometricCommand.device_id, func.count())
        .where(BiometricCommand.status.in_(("pending", "sent")))
        .group_by(BiometricCommand.device_id)
    )).all())
    devices = (await db.scalars(select(BiometricDevice).order_by(BiometricDevice.name, BiometricDevice.id))).all()
    out = []
    for device in devices:
        item = DeviceOut.model_validate(device)
        item.status = push.effective_status(device)
        item.user_count = counts.get(device.id, 0)
        item.pending_commands = waiting.get(device.id, 0)
        out.append(item)
    return out


@router.post("/devices", response_model=DeviceOut, status_code=status.HTTP_201_CREATED)
async def add_device(data: DeviceIn, db: DB):
    if await db.scalar(select(func.count()).select_from(BiometricDevice)) >= MAX_DEVICES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"You can have at most {MAX_DEVICES} devices.")
    push_mode = data.mode == "push"
    device = BiometricDevice(
        name=data.name, mode=data.mode, location=data.location, port=data.port,
        ip_address=None if push_mode else data.ip_address, serial_number=data.serial_number if push_mode else None,
    )
    db.add(device)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail=DUPLICATE) from None
    return await _device_out(db, device)


@router.get("/devices/{device_id}", response_model=DeviceOut)
async def get_device(device_id: int, db: DB):
    return await _device_out(db, await _device(db, device_id))


@router.patch("/devices/{device_id}", response_model=DeviceOut)
async def update_device(device_id: int, data: DeviceUpdate, db: DB):
    device = await _device(db, device_id)
    changes = data.model_dump(exclude_none=True)
    moved = any(changes.get(k, getattr(device, k)) != getattr(device, k) for k in ("mode", "ip_address", "port", "serial_number"))
    for field, value in changes.items():
        setattr(device, field, value)
    if device.mode == "push":
        device.ip_address = None
        if not device.serial_number:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Enter the device's serial number.")
    else:
        device.serial_number = None
        if not device.ip_address:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Enter the device's IP address.")
    if moved:
        device.status, device.last_error, device.last_seen_at = "unknown", "", None  # a new address has not been tried yet
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail=DUPLICATE) from None
    return await _device_out(db, device)


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_device(device_id: int, db: DB):
    """Forget the device here: its users and attendance are deleted from the website. The terminal itself is not touched."""
    await db.delete(await _device(db, device_id))
    await db.commit()


@router.post("/devices/{device_id}/test", response_model=DeviceCheck)
async def test_device(device_id: int, db: DB, gateway: Gateway):
    device = await _device(db, device_id)
    if device.mode == "push":
        # We cannot call a push device; it calls us. So: has it been in touch lately?
        state = push.effective_status(device)
        if state == "online":
            return DeviceCheck(ok=True, detail=f"The device (serial {device.serial_number}) is in touch with the website.", device=await _device_out(db, device))
        detail = (
            f"The device (serial {device.serial_number}) has not contacted the website yet. "
            "Check its Cloud Server settings and that its serial number matches."
            if state == "unknown" else
            f"No contact from the device (serial {device.serial_number}) for a few minutes. Check that it is on and has internet."
        )
        return DeviceCheck(ok=False, detail=detail, device=await _device_out(db, device))
    async with device_lock(device.id):
        try:
            detail = await gateway.info(device)
        except DeviceError as exc:
            await mark_offline(db, device, exc)
            return DeviceCheck(ok=False, detail=str(exc), device=await _device_out(db, await _device(db, device_id)))
        mark_online(device)
        await db.commit()
    return DeviceCheck(ok=True, detail=detail, device=await _device_out(db, device))


@router.post("/devices/{device_id}/sync", response_model=SyncResult)
async def sync(device_id: int, db: DB, gateway: Gateway):
    """Read the device's users and scans, and send it any user it is missing."""
    device = await _device(db, device_id)
    if not device.is_active:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="This device is switched off. Turn it on first.")
    if device.mode == "push":
        # A push device sends scans by itself. Here: send it again everyone it does not have yet, and ask it
        # to upload anything it has not sent.
        missing = (await db.scalars(select(BiometricUser).where(BiometricUser.device_id == device.id, BiometricUser.on_device.is_(False)))).all()
        for user in missing:
            push.queue(db, device, push.set_user_command(user.device_uid, user.name, new=True))
        push.queue(db, device, "CHECK")
        device.last_sync_at = _now()
        await db.commit()
        return SyncResult(users_from_device=0, users_sent_to_device=len(missing), attendance_added=0, device=await _device_out(db, device))
    async with device_lock(device.id):
        try:
            counts = await sync_device(db, device, gateway)
        except DeviceError as exc:
            raise _bad_gateway(exc) from None
    return SyncResult(**counts, device=await _device_out(db, device))


# ----- Users --------------------------------------------------------------------------------------------------------


@router.get("/users", response_model=UserPage)
async def list_users(
    db: DB,
    device_id: int | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    page: int = 1,
    page_size: int = 50,
):
    page, page_size = page_params(page, page_size)
    query = select(BiometricUser, BiometricDevice.name).join(BiometricDevice, BiometricDevice.id == BiometricUser.device_id)
    if device_id is not None:
        query = query.where(BiometricUser.device_id == device_id)
    if q and q.strip():
        query = query.where(BiometricUser.name.ilike(f"%{q.strip()}%"))
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = (await db.execute(query.order_by(BiometricUser.name, BiometricUser.id).offset((page - 1) * page_size).limit(page_size))).all()
    return UserPage(
        items=[_user_out(user, name) for user, name in rows], total=total, page=page, page_size=page_size, pages=pages_for(total, page_size)
    )


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def add_user(data: UserIn, db: DB, gateway: Gateway):
    """Add a person and send them to the device. They then enroll their finger on the device itself."""
    device = await _device(db, data.device_id)
    if not device.is_active:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="This device is switched off. Turn it on first.")
    async with device_lock(device.id):
        uid = data.device_uid or await next_free_uid(db, device.id)
        if uid is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="This device has no free user numbers left.")
        if await db.scalar(select(BiometricUser.id).where(BiometricUser.device_id == device.id, BiometricUser.device_uid == uid)):
            raise HTTPException(status.HTTP_409_CONFLICT, detail=f"User number {uid} is already used on this device.")
        if device.mode == "push":
            # Handed to the device the next time it asks (every few seconds); on_device turns true when it confirms.
            user = BiometricUser(device_id=device.id, device_uid=uid, name=data.name, on_device=False)
            db.add(user)
            push.queue(db, device, push.set_user_command(uid, data.name, new=True))
            await db.commit()
            return _user_out(user, device.name)
        try:
            await gateway.set_user(device, uid, data.name, new=True)
        except NumberTaken:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                detail=f"Number {uid} is already used by someone on the device. Press “Sync now” to read them, or choose another number.",
            ) from None
        except DeviceError as exc:
            await mark_offline(db, device, exc)
            raise _bad_gateway(exc) from None
        user = BiometricUser(device_id=device.id, device_uid=uid, name=data.name, on_device=True)
        db.add(user)
        mark_online(device)
        await db.commit()
    return _user_out(user, device.name)


@router.get("/users/{user_id}", response_model=UserOut)
async def get_user(user_id: int, db: DB):
    user = await _user(db, user_id)
    return _user_out(user, (await db.get(BiometricDevice, user.device_id)).name)


@router.patch("/users/{user_id}", response_model=UserOut)
async def rename_user(user_id: int, data: UserUpdate, db: DB, gateway: Gateway):
    """Rename a person, on the device too."""
    user = await _user(db, user_id)
    device = await db.get(BiometricDevice, user.device_id)
    if data.name != user.name and device.mode == "push":
        push.queue(db, device, push.set_user_command(user.device_uid, data.name, new=not user.on_device))
        user.name = data.name
        await db.commit()
    elif data.name != user.name:
        async with device_lock(device.id):
            if device.is_active and user.on_device:
                try:
                    await gateway.set_user(device, user.device_uid, data.name)
                except DeviceError as exc:
                    await mark_offline(db, device, exc)
                    raise _bad_gateway(exc) from None
            user.name = data.name
            await db.commit()
    return _user_out(user, device.name)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: int, db: DB, gateway: Gateway):
    """Delete a person: from the device (with their fingerprint), and with all their attendance."""
    user = await _user(db, user_id)
    device = await db.get(BiometricDevice, user.device_id)
    if device.mode == "push":
        # Also while the device is switched off: it carries this out once it is on again.
        push.queue(db, device, push.delete_user_command(user.device_uid))
        await db.delete(user)
        await db.commit()
        return
    async with device_lock(device.id):
        if device.is_active and user.on_device:
            try:
                await gateway.delete_user(device, user.device_uid)
            except DeviceError as exc:
                await mark_offline(db, device, exc)
                raise _bad_gateway(exc) from None
        # Remember it, so the old scans in the device's log do not go to the next person with this number.
        db.add(BiometricCommand(device_id=device.id, command=push.delete_user_command(user.device_uid), status="done", done_at=_now()))
        await db.delete(user)
        await db.commit()


# ----- Attendance ---------------------------------------------------------------------------------------------------


@router.get("/attendance", response_model=AttendancePage)
async def list_attendance(
    db: DB,
    device_id: int | None = None,
    user_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 50,
):
    page, page_size = page_params(page, page_size)
    query = (
        select(AttendanceRecord, BiometricUser, BiometricDevice.name)
        .join(BiometricUser, BiometricUser.id == AttendanceRecord.user_id)
        .join(BiometricDevice, BiometricDevice.id == BiometricUser.device_id)
    )
    if device_id is not None:
        query = query.where(BiometricUser.device_id == device_id)
    if user_id is not None:
        query = query.where(AttendanceRecord.user_id == user_id)
    if date_from is not None:
        query = query.where(AttendanceRecord.day >= date_from)
    if date_to is not None:
        query = query.where(AttendanceRecord.day <= date_to)
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = (await db.execute(query.order_by(AttendanceRecord.check_in.desc(), AttendanceRecord.id.desc()).offset((page - 1) * page_size).limit(page_size))).all()
    now = datetime.now(UTC)
    items = [
        AttendanceOut(
            id=r.id, user_id=u.id, user_name=u.name, device_id=u.device_id, device_name=device_name,
            day=r.day, check_in=r.check_in, check_out=r.check_out, hours=attendance.hours(r), status=attendance.status(r, now), source=r.source,
        )
        for r, u, device_name in rows
    ]
    return AttendancePage(items=items, total=total, page=page, page_size=page_size, pages=pages_for(total, page_size))


# ----- Scans: fixing a day -----------------------------------------------------------------------------------------
# Shifts are worked out from the scans (app/services/attendance.py). To fix one, add the scan the person forgot,
# or set aside a scan that was a mistake; the person's shifts are then worked out again.

MAX_SCAN_RANGE_DAYS = 62


@router.get("/users/{user_id}/scans", response_model=list[ScanOut])
async def list_scans(user_id: int, db: DB, date_from: date, date_to: date):
    """A person's scans, set-aside ones included, between two dates (the hotel's days)."""
    await _user(db, user_id)
    if not (2000 <= date_from.year and date_to.year <= 2100):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Choose dates between 2000 and 2100.")
    if date_to < date_from or (date_to - date_from).days > MAX_SCAN_RANGE_DAYS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"Choose a range of at most {MAX_SCAN_RANGE_DAYS} days.")
    start = attendance.local_to_utc(datetime.combine(date_from, datetime.min.time()))
    end = attendance.local_to_utc(datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
    rows = (await db.scalars(
        select(AttendanceScan).where(AttendanceScan.user_id == user_id, AttendanceScan.at >= start, AttendanceScan.at < end).order_by(AttendanceScan.at)
    )).all()
    return [ScanOut.model_validate(row, from_attributes=True) for row in rows]


@router.post("/users/{user_id}/scans", response_model=ScanOut, status_code=status.HTTP_201_CREATED)
async def add_scan(user_id: int, data: ScanIn, db: DB):
    """Add a scan the person forgot (for example their check-out). The time is the hotel's local time."""
    await _user(db, user_id)
    await attendance.lock_person(db, user_id)
    local = data.at.astimezone(settings.tz).replace(tzinfo=None) if data.at.tzinfo else data.at
    at = attendance.local_to_utc(local.replace(second=0, microsecond=0))
    if at > datetime.now(UTC) + timedelta(minutes=5):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="That time is in the future.")
    existing = await db.scalar(select(AttendanceScan).where(AttendanceScan.user_id == user_id, AttendanceScan.at == at))
    if existing is not None and not existing.ignored:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="There is already a scan at that time.")
    if existing is not None:
        existing.ignored = False  # bring back the one that was set aside
        scan = existing
    else:
        scan = AttendanceScan(user_id=user_id, at=at, source="manual")
        db.add(scan)
    await db.flush()
    await attendance.rebuild(db, user_id, at)
    await db.commit()
    return ScanOut.model_validate(scan, from_attributes=True)


@router.patch("/scans/{scan_id}", response_model=ScanOut)
async def update_scan(scan_id: int, data: ScanUpdate, db: DB):
    """Set a scan aside (ignored: true), for example a tap by mistake, or count it again (ignored: false)."""
    scan = await db.get(AttendanceScan, scan_id)
    if scan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Scan not found.")
    await attendance.lock_person(db, scan.user_id)
    await db.refresh(scan)
    if scan.ignored != data.ignored:
        scan.ignored = data.ignored
        await db.flush()
        await attendance.rebuild(db, scan.user_id, scan.at)
        await db.commit()
    return ScanOut.model_validate(scan, from_attributes=True)
