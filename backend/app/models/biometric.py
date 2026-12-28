from datetime import date, datetime

from sqlalchemy import Boolean, Date, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TimestampMixin, UTCDateTime, utcnow

# The biggest user number a ZKTeco device accepts (16-bit).
MAX_DEVICE_UID = 65535


class BiometricDevice(TimestampMixin, Base):
    """A fingerprint terminal the hotel owns (ZKTeco).

    mode "pull": the website connects to the device (TCP, port 4370), so the device must be reachable from the server.
    mode "push": the device connects to the website itself (ADMS / "Cloud Server", see app/api/routes/iclock.py) and is
    known by its serial number; it then has no address here.
    """

    __tablename__ = "biometric_devices"
    __table_args__ = (
        UniqueConstraint("ip_address", "port", name="uq_biometric_devices_address"),
        UniqueConstraint("serial_number", name="uq_biometric_devices_serial_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    mode: Mapped[str] = mapped_column(String(10), nullable=False, default="pull")
    ip_address: Mapped[str | None] = mapped_column(String(255), nullable=True)  # pull devices only
    serial_number: Mapped[str | None] = mapped_column(String(50), nullable=True)  # push devices only
    port: Mapped[int] = mapped_column(Integer, nullable=False, default=4370)
    location: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # unknown (never tried), online or offline: the result of the last time we talked to it
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="unknown")
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_error: Mapped[str] = mapped_column(String(300), nullable=False, default="")


class BiometricUser(TimestampMixin, Base):
    """A person who can scan on a device. `device_uid` is their number on that device."""

    __tablename__ = "biometric_users"
    __table_args__ = (
        UniqueConstraint("device_id", "device_uid", name="uq_biometric_users_device_uid"),
        Index("ix_biometric_users_name", "name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("biometric_devices.id", ondelete="CASCADE"), nullable=False)
    device_uid: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    # True once the person exists on the device (they then enroll their finger there)
    on_device: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class AttendanceScan(Base):
    """Every fingerprint scan, as the device recorded it. Attendance (the shifts below) is worked out from these.

    Admins can add a scan a person forgot (source "manual") or set a wrong one aside (ignored); the shifts are then
    worked out again. See app/services/attendance.py.
    """

    __tablename__ = "attendance_scans"
    __table_args__ = (UniqueConstraint("user_id", "at", name="uq_attendance_scans_user_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("biometric_users.id", ondelete="CASCADE"), nullable=False)
    at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    source: Mapped[str] = mapped_column(String(10), nullable=False, default="device")  # device or manual
    ignored: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)


class AttendanceRecord(Base):
    """One shift: a check-in and the check-out that pairs with it. Scans pair in order (in, out, in, out...), so a
    night shift that ends after midnight is one record, which belongs to the day it started (`day`).

    check_out is empty while the person is still at work, and stays empty with missed_checkout set when their next
    scan came so late (the max shift hours) that it had to be a new check-in.
    """

    __tablename__ = "attendance_records"
    __table_args__ = (
        Index("ix_attendance_records_user_check_in", "user_id", "check_in"),
        Index("ix_attendance_records_day", "day"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("biometric_users.id", ondelete="CASCADE"), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)  # the hotel's local date
    check_in: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    check_out: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    source: Mapped[str] = mapped_column(String(10), nullable=False, default="device")
    missed_checkout: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class BiometricCommand(Base):
    """Something for a push device to do, handed to it the next time it asks (GET /iclock/getrequest).

    status: pending (waiting for the device), sent (handed over, no answer yet), done, failed.
    """

    __tablename__ = "biometric_commands"
    __table_args__ = (Index("ix_biometric_commands_device_status", "device_id", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("biometric_devices.id", ondelete="CASCADE"), nullable=False)
    command: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")
    # The device's answer: 0 = done, below 0 = refused
    return_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    done_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
