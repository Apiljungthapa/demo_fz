"""The address a ZKTeco device in push mode (ADMS / "Cloud Server") talks to. See app/services/biometric_push.py.

Devices have these paths built in, so they live at /iclock, not under /api. Only a device whose serial number an admin
has added (as a push device, switched on) gets anything back; anything else gets 404 and changes nothing.
Answers are plain text, the way the devices expect them.
"""

import logging

from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse

from app.api.deps import DB
from app.services import biometric_push as push
from app.services import live

log = logging.getLogger(__name__)
router = APIRouter(prefix="/iclock", include_in_schema=False)

MAX_BODY_BYTES = 10 * 1024 * 1024  # a device uploading its whole log stays well below this


def _text(body: str, status_code: int = 200) -> PlainTextResponse:
    return PlainTextResponse(body, status_code=status_code)


UNKNOWN = "Unknown device"


async def _body(request: Request) -> str | None:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BODY_BYTES:
            return None
    return data.decode("utf-8", errors="replace")


@router.get("/cdata")
@router.get("/cdata.aspx")
async def handshake(db: DB, SN: str = ""):  # noqa: N803 - the device's own parameter name
    """The device starts up and asks for its settings."""
    device = await push.find_device(db, SN)
    if device is None:
        return _text(UNKNOWN, 404)
    if push.seen(device):
        await db.commit()
    return _text(push.options(device.serial_number))


@router.post("/cdata")
@router.post("/cdata.aspx")
async def upload(request: Request, db: DB, SN: str = "", table: str = ""):  # noqa: N803
    """Scans (table=ATTLOG) and people enrolled on the device (OPERLOG / USERINFO). Other tables are accepted and ignored."""
    body = await _body(request)
    if body is None:
        return _text("Too large", 413)
    device = await push.find_device(db, SN)
    if device is None:
        return _text(UNKNOWN, 404)
    push.seen(device)
    table = table.upper()
    lines = sum(1 for line in body.splitlines() if line.strip())
    changed = 0
    if table == "ATTLOG":
        changed = await push.save_scans(db, device, push.parse_scans(body))
    elif table in ("OPERLOG", "USERINFO", "USER"):
        changed = await push.save_users(db, device, push.parse_users(body))
    device.last_sync_at = push._now()
    await db.commit()
    if changed:
        await live.publish(("biometric", "payroll"))  # open attendance screens show the new scans
    return _text(f"OK: {lines}")


@router.get("/getrequest")
@router.get("/getrequest.aspx")
async def get_request(db: DB, SN: str = ""):  # noqa: N803
    """The device asks, every few seconds, whether there is anything for it to do."""
    device = await push.find_device(db, SN)
    if device is None:
        return _text(UNKNOWN, 404)
    push.seen(device)
    rows = await push.next_commands(db, device)
    await db.commit()
    return _text(push.format_commands(rows))


@router.post("/devicecmd")
@router.post("/devicecmd.aspx")
async def command_results(request: Request, db: DB, SN: str = ""):  # noqa: N803
    """How the commands went."""
    body = await _body(request)
    if body is None:
        return _text("Too large", 413)
    device = await push.find_device(db, SN)
    if device is None:
        return _text(UNKNOWN, 404)
    push.seen(device)
    await push.save_results(db, device, body)
    await db.commit()
    await live.publish(("biometric",))
    return _text("OK")


@router.get("/ping")
async def ping(db: DB, SN: str = ""):  # noqa: N803
    device = await push.find_device(db, SN)
    if device is None:
        return _text(UNKNOWN, 404)
    if push.seen(device):
        await db.commit()
    return _text("OK")
