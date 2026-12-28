from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.core.security import MAX_PASSWORD_BYTES
from app.schemas.common import ORMModel


def check_password_strength(value: str) -> str:
    if len(value.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError("Password is too long (72 bytes at most)")
    if len(value) < 10:
        raise ValueError("Password must be at least 10 characters")
    if value.isdigit() or value.isalpha():
        raise ValueError("Use letters and numbers or symbols in the password")
    return value


class LoginIn(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=200)]
    # Which login page was used. Admins sign in on the admin page, staff on the staff page.
    portal: Literal["admin", "staff"] = "admin"


class AdminOut(ORMModel):
    id: int
    email: str
    full_name: str
    role: str
    user_type: str
    # Every part this login may open (all of them for the owner)
    permissions: list[str] = Field(validation_alias="granted")
    last_login_at: datetime | None


class SessionOut(BaseModel):
    """The answer to a login. The login itself is in a cookie the page cannot read, so no token is returned."""

    expires_at: datetime
    admin: AdminOut


class AuditOut(ORMModel):
    id: int
    created_at: datetime
    actor_id: int | None
    actor_email: str
    actor_name: str
    actor_role: str
    action: str
    summary: str
    target_type: str
    target_id: str
    details: dict | None
    ip: str


class AuditPage(BaseModel):
    items: list[AuditOut]
    total: int
    page: int
    page_size: int
    pages: int


class AuditRemove(BaseModel):
    ids: Annotated[list[int], Field(min_length=1, max_length=200)]


class PasswordChange(BaseModel):
    current_password: Annotated[str, Field(min_length=1, max_length=200)]
    new_password: str

    @field_validator("new_password")
    @classmethod
    def strong_enough(cls, value: str) -> str:
        return check_password_strength(value)

    @model_validator(mode="after")
    def differs(self) -> "PasswordChange":
        if self.current_password == self.new_password:
            raise ValueError("The new password must be different from the current one")
        return self


class StaffOut(ORMModel):
    id: int
    email: str
    full_name: str
    role: str
    user_type: str
    permissions: list[str] = Field(validation_alias="granted")
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime


UserType = Literal["owner", "manager", "reception", "waiter", "kitchen", "store"]


class StaffCreate(BaseModel):
    email: EmailStr
    full_name: Annotated[str, Field(min_length=1, max_length=120)]
    password: str
    user_type: UserType = "reception"
    # The ticked parts. Left out, the type's usual ones are used.
    permissions: list[str] | None = None

    @field_validator("password")
    @classmethod
    def strong_enough(cls, value: str) -> str:
        return check_password_strength(value)


class StaffUpdate(BaseModel):
    full_name: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    is_active: bool | None = None
    password: str | None = None
    user_type: UserType | None = None
    permissions: list[str] | None = None

    @field_validator("password")
    @classmethod
    def strong_enough(cls, value: str | None) -> str | None:
        return check_password_strength(value) if value is not None else None


class PermissionItem(BaseModel):
    key: str
    label: str
    hint: str


class PermissionGroup(BaseModel):
    group: str
    items: list[PermissionItem]


class UserTypeInfo(BaseModel):
    key: str
    label: str
    access: str
    permissions: list[str]


class StaffOptions(BaseModel):
    groups: list[PermissionGroup]
    types: list[UserTypeInfo]
    # What the person asking may give to others (a manager cannot hand out more than they have).
    can_grant: list[str]
    can_add_owner: bool
