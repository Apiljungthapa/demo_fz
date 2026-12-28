from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEV_SECRET = "dev-only-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Literal["development", "production", "test"] = "development"
    app_name: str = "ForthPOS API"

    # MySQL through the asyncio driver aiomysql. utf8mb4 stores every character, emoji included.
    database_url: str = "mysql+aiomysql://forthpos:forthpos@localhost:3306/forthpos?charset=utf8mb4"

    secret_key: str = DEV_SECRET
    # How long an admin or staff login lasts, in minutes (12 hours). Then they log in again.
    access_token_expire_minutes: int = 720
    # The login cookie is only sent over HTTPS when this is on. Default: on in production, off while you develop.
    cookie_secure: bool | None = None

    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    public_site_url: str = "http://localhost:5173"

    media_root: Path = Path("media")
    media_url: str = "/media"
    max_upload_mb: int = 8

    # Folder with the built website (frontend/dist). When set, this program also serves the website itself, so the whole
    # system runs as one program on one address (used by the demo). Empty: something else, like nginx, serves it.
    frontend_dist: Path | None = None

    # Biometric terminals: sync every device this often, in seconds. 0 = only when an admin presses "Sync".
    biometric_poll_seconds: int = 0
    # Attendance pairs scans in order: in, out, in, out... A scan this many hours or more after a check-in is not its
    # check-out but a new check-in (the person forgot to check out). Scans this close to the one before are double taps.
    attendance_max_shift_hours: float = 14
    attendance_double_tap_minutes: float = 5

    hotel_timezone: str = "Asia/Kathmandu"
    max_stay_nights: int = 30
    booking_window_days: int = 365

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [o.strip().rstrip("/") for o in value.split(",") if o.strip()]
        return value

    @field_validator("database_url")
    @classmethod
    def use_async_driver(cls, value: str) -> str:
        """Accept plain mysql:// and sqlite:// addresses and use the asyncio drivers for them."""
        for plain, driver in (
            ("mysql://", "mysql+aiomysql://"),
            ("mysql+pymysql://", "mysql+aiomysql://"),
            ("sqlite://", "sqlite+aiosqlite://"),
        ):
            if value.startswith(plain):
                value = driver + value.removeprefix(plain)
        if value.startswith("mysql+aiomysql://") and "charset=" not in value:
            value += ("&" if "?" in value else "?") + "charset=utf8mb4"
        if not value.startswith(("mysql+aiomysql://", "sqlite+aiosqlite://")):
            raise ValueError("DATABASE_URL must be a MySQL address, like mysql+aiomysql://user:password@host:3306/database")
        return value

    @field_validator("media_url")
    @classmethod
    def strip_media_url(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("hotel_timezone")
    @classmethod
    def check_timezone(cls, value: str) -> str:
        ZoneInfo(value)  # raises if unknown
        return value

    @model_validator(mode="after")
    def check_production_secret(self) -> "Settings":
        if self.environment == "production" and (self.secret_key == DEV_SECRET or len(self.secret_key) < 32):
            raise ValueError("SECRET_KEY must be set to a random string of at least 32 characters in production")
        return self

    @property
    def secure_cookies(self) -> bool:
        return self.is_production if self.cookie_secure is None else self.cookie_secure

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.hotel_timezone)  # ZoneInfo caches instances itself

    def now(self) -> datetime:
        return datetime.now(self.tz)

    def today(self) -> date:
        return self.now().date()


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
