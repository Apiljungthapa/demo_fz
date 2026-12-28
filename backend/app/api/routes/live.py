"""The live-updates socket of the admin panel and the front desk: GET /api/admin/live (WebSocket).

The browser logs in with the same cookie as every other admin request (it sends cookies with the WebSocket
handshake; `?portal=admin|staff` says which of the two logins this tab uses, as the X-Portal header does elsewhere).
A page on another website could also make the browser open this socket with our cookie, so the Origin must be ours.
Scripts and tests may send `Authorization: Bearer <token>` instead.

Messages from the server: {"type": "hello"}, {"type": "booking.new", "ids": [...]}, {"type": "changed", "topics": [...]},
{"type": "pong"}. The page sends "ping" every half minute; a socket that is silent for 90 seconds is closed.
"""
import asyncio
from time import monotonic

from fastapi import WebSocket, WebSocketDisconnect

from app.api.deps import PORTALS, admin_for, request_portal, same_site, session_cookie
from app.core.database import SessionLocal
from app.core.security import decode_access_token
from app.services.live import Client, hub

SILENCE_LIMIT = 90  # seconds without a ping before the server gives up on the tab
RECHECK_EVERY = 300  # seconds between checks that the login is still valid (paused account, new password, expiry)
LOGIN_ENDED = 4401  # close code: log in again (the page stops reconnecting)


def _token(ws: WebSocket) -> str | None:
    auth = ws.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    portal = ws.query_params.get("portal", "").lower()
    portal = portal if portal in PORTALS else request_portal(ws)
    if portal:
        return ws.cookies.get(session_cookie(portal))
    return next((ws.cookies[c] for c in map(session_cookie, PORTALS) if c in ws.cookies), None)


async def _account(token: str | None):
    payload = decode_access_token(token) if token else None
    async with SessionLocal() as db:
        return await admin_for(db, payload)


async def live_socket(ws: WebSocket) -> None:
    origin = ws.headers.get("origin")
    if origin and not same_site(ws, origin):
        await ws.close(code=1008)  # refused before it opens: a page on another website
        return
    token = _token(ws)
    admin = await _account(token)
    await ws.accept()
    if admin is None:
        await ws.close(code=LOGIN_ENDED)
        return
    client = Client(ws=ws, admin_id=admin.id, permissions=frozenset(admin.granted))
    await hub.join(client)
    try:
        await client.send({"type": "hello", "booking_alerts": client.gets_booking_alerts})
        checked = monotonic()
        while True:
            text = await asyncio.wait_for(ws.receive_text(), timeout=SILENCE_LIMIT)
            if monotonic() - checked > RECHECK_EVERY:
                checked = monotonic()
                admin = await _account(token)
                if admin is None:
                    await ws.close(code=LOGIN_ENDED)
                    break
                client.permissions = frozenset(admin.granted)
            if text == "ping":
                await client.send({"type": "pong"})
    except TimeoutError:  # the tab went quiet (sleeping laptop, lost network): close; the page reconnects when it wakes
        try:
            await ws.close()
        except RuntimeError:
            pass
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        hub.leave(client)
