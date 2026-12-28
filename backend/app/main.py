import asyncio
import logging
import mimetypes
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api.routes import bookings, gallery, iclock, live, menu, rooms
from app import pos
from app.api.routes.admin import router as admin_router
from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.services import biometric
from app.services.live import publish as publish_live, topics_for

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

settings.media_root.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    log.info("Starting %s (%s)", settings.app_name, settings.environment)
    await asyncio.to_thread(pos.ensure_defaults)
    poller = None
    if settings.biometric_poll_seconds > 0:
        poller = asyncio.create_task(biometric.poll_forever(SessionLocal))
    yield
    if poller is not None:
        poller.cancel()
    await engine.dispose()  # close pooled database connections on shutdown


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None if settings.is_production else "/api/docs",
    redoc_url=None,
    openapi_url=None if settings.is_production else "/api/openapi.json",
)


class SecurityHeaders:
    """Adds standard security headers to every response."""

    HEADERS = [
        (b"x-content-type-options", b"nosniff"),
        (b"x-frame-options", b"DENY"),
        (b"referrer-policy", b"strict-origin-when-cross-origin"),
        (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
    ]

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                names = {k.lower() for k, _ in message.get("headers", [])}
                message.setdefault("headers", [])
                message["headers"] = list(message["headers"]) + [h for h in self.HEADERS if h[0] not in names]
            await send(message)

        await self.app(scope, receive, send_with_headers)


class LiveNews:
    """After a change succeeds (POST, PUT, PATCH, DELETE under /api), tell every open screen that shows that part
    (see app/services/live.py). This runs after the response has gone out, so it never slows the change down."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        topics = topics_for(scope["method"], scope["path"]) if scope["type"] == "http" else ()
        if not topics:
            return await self.app(scope, receive, send)
        status_code = 0

        async def watch(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        await self.app(scope, receive, watch)
        if 0 < status_code < 400:
            await publish_live(topics)


app.add_middleware(LiveNews)
app.add_middleware(SecurityHeaders)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Content-Disposition"],
    max_age=600,
)


FRIENDLY_ERRORS = {
    "missing": "This is required.",
    "string_too_short": "This is too short.",
    "string_too_long": "This is too long.",
    "literal_error": "Choose one of the options.",
    "enum": "Choose one of the options.",
    "int_parsing": "Enter a whole number.",
    "decimal_parsing": "Enter a number.",
    "date_from_datetime_parsing": "Enter a date.",
    "date_parsing": "Enter a date.",
    "greater_than_equal": "This number is too small.",
    "less_than_equal": "This number is too large.",
}


def friendly_message(err: dict) -> str:
    kind = err.get("type", "")
    if kind == "string_too_short" and err.get("ctx", {}).get("min_length") == 1:
        return "This is required."
    if kind == "value_error" and "email" in err.get("msg", "").lower():
        return "Enter an email address like name@example.com."
    if kind in FRIENDLY_ERRORS:
        return FRIENDLY_ERRORS[kind]
    message = err.get("msg", "This value is not valid.").removeprefix("Value error, ")
    return message[:1].upper() + message[1:]


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    """Turn validation errors into one sentence plus a plain message per form field."""
    errors: dict[str, str] = {}
    for err in exc.errors():
        loc = [str(p) for p in err.get("loc", ()) if p not in ("body", "query", "path")]
        field = loc[0] if loc else "form"
        errors.setdefault(field, friendly_message(err))
    first = next(iter(errors.values()), "Please check the form.")
    detail = first if len(errors) == 1 else "Please check the highlighted fields."
    return JSONResponse(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, content={"detail": detail, "errors": errors})


@app.exception_handler(biometric.DeviceBusy)
async def device_busy(_: Request, exc: biometric.DeviceBusy):
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": "The device is busy with another sync. Try again in a moment."})


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Something went wrong on our side. Please try again in a moment."},
    )


@app.get("/api/health", tags=["health"])
async def health():
    async with SessionLocal() as db:
        await db.execute(text("SELECT 1"))
    return {"status": "ok"}


app.include_router(rooms.router, prefix="/api")
app.include_router(bookings.router, prefix="/api")
app.include_router(gallery.router, prefix="/api")
app.include_router(menu.router, prefix="/api")
app.include_router(admin_router, prefix="/api")
app.include_router(pos.router, prefix="/api/admin")
app.include_router(iclock.router)  # biometric devices in push mode: their paths are fixed, so no /api
app.add_api_websocket_route("/api/admin/live", live.live_socket)

# Every photo is saved as WebP. Windows has no entry for it in its registry, so the files would be sent as
# "application/octet-stream" there; say what they are.
mimetypes.add_type("image/webp", ".webp")
app.mount(settings.media_url, StaticFiles(directory=settings.media_root, check_dir=False), name="media")


if settings.frontend_dist:
    SITE = settings.frontend_dist.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def website(path: str):
        """The built website: its files, and index.html for every page address (the page itself reads the address)."""
        if path.startswith(("api/", "iclock/")):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        file = (SITE / path).resolve()
        if path and file.is_relative_to(SITE) and file.is_file():
            forever = path.startswith("assets/")  # their names change with every build
            return FileResponse(file, headers={"Cache-Control": "public, max-age=31536000, immutable" if forever else "no-cache"})
        if path.startswith("assets/"):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        return FileResponse(SITE / "index.html", headers={"Cache-Control": "no-cache"})
