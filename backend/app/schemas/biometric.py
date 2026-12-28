import ipaddress
import re
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from app.models.biometric import MAX_DEVICE_UID
from app.schemas.common import ORMModel, Page

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
HOSTNAME = re.compile(r"^(?=.{1,253}$)([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")


def check_address(value: str) -> str:
    value = value.strip()
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        pass
    if HOSTNAME.match(value):
        return value.lower()
    raise ValueError("Enter an IP address (like 192.168.1.50) or a host name")


SERIAL = re.compile(r"^[A-Za-z0-9_-]{1,50}$")
Mode = Literal["pull", "push"]


def check_serial(value: str) -> str:
    value = value.strip().upper()
    if not SERIAL.match(value):
        raise ValueError("Enter the serial number shown on the device (letters and numbers, like CQZ7224160069)")
    return value


class DeviceIn(BaseModel):
    name: Name
    # pull: the website connects to the device at ip_address:port. push: the device connects to the website (ADMS)
    # and is known by serial_number.
    mode: Mode = "pull"
    ip_address: str | None = None
    port: Annotated[int, Field(ge=1, le=65535)] = 4370
    serial_number: str | None = None
    location: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""

    @field_validator("ip_address")
    @classmethod
    def _check_address(cls, value: str | None) -> str | None:
        return None if value is None or not value.strip() else check_address(value)

    @field_validator("serial_number")
    @classmethod
    def _check_serial(cls, value: str | None) -> str | None:
        return None if value is None or not value.strip() else check_serial(value)

    @model_validator(mode="after")
    def _needs(self):
        if self.mode == "pull" and not self.ip_address:
            raise ValueError("Enter the device's IP address")
        if self.mode == "push" and not self.serial_number:
            raise ValueError("Enter the device's serial number")
        return self


class DeviceUpdate(BaseModel):
    name: Name | None = None
    mode: Mode | None = None
    ip_address: str | None = None
    port: Annotated[int, Field(ge=1, le=65535)] | None = None
    serial_number: str | None = None
    location: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    is_active: bool | None = None

    @field_validator("ip_address")
    @classmethod
    def _check(cls, value: str | None) -> str | None:
        return None if value is None else check_address(value)

    @field_validator("serial_number")
    @classmethod
    def _check_serial(cls, value: str | None) -> str | None:
        return None if value is None else check_serial(value)


class DeviceOut(ORMModel):
    id: int
    name: str
    mode: str
    ip_address: str | None
    port: int
    serial_number: str | None
    location: str
    is_active: bool
    status: str
    last_seen_at: datetime | None
    last_sync_at: datetime | None
    last_error: str
    user_count: int = 0
    pending_commands: int = 0  # push devices: changes waiting for the device to pick them up


class DeviceCheck(BaseModel):
    """The answer to "test connection"."""

    ok: bool
    detail: str
    device: DeviceOut


class SyncResult(BaseModel):
    users_from_device: int
    users_sent_to_device: int
    attendance_added: int
    device: DeviceOut


class UserIn(BaseModel):
    device_id: int
    name: Name
    # Their number on the device. Leave empty to take the next free number.
    device_uid: Annotated[int, Field(ge=1, le=MAX_DEVICE_UID)] | None = None


class UserUpdate(BaseModel):
    name: Name


class UserOut(ORMModel):
    id: int
    device_id: int
    device_name: str = ""
    device_uid: int
    name: str
    on_device: bool
    created_at: datetime


class AttendanceOut(BaseModel):
    """One shift. `day` is the day it started (a night shift ends the next morning)."""

    id: int
    user_id: int
    user_name: str
    device_id: int
    device_name: str
    day: date
    check_in: datetime
    check_out: datetime | None
    hours: float | None  # empty until checked out
    status: Literal["complete", "working", "missed_checkout"]
    source: str  # device, or manual when an admin added one of its scans


class ScanOut(BaseModel):
    id: int
    user_id: int
    at: datetime
    source: str
    ignored: bool


class ScanIn(BaseModel):
    """A scan the person forgot, in the hotel's local time (for example 2026-12-28T06:00)."""

    at: datetime

    @field_validator("at")
    @classmethod
    def _sensible(cls, value: datetime) -> datetime:
        if not 2020 <= value.year <= 2100:
            raise ValueError("Check the year of this date")
        return value


class ScanUpdate(BaseModel):
    ignored: bool


DevicePage = Page[DeviceOut]
UserPage = Page[UserOut]
AttendancePage = Page[AttendanceOut]
