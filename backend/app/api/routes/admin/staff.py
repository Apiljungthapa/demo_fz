from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from app.api.deps import DB, permitted
from app.core.permissions import ALL_PERMISSIONS, OWNER_GIVES, PERMISSION_GROUPS, USER_TYPES, clean_permissions
from app.core.security import hash_password
from app.models import AdminUser
from app.schemas.admin import (
    PermissionGroup, PermissionItem, StaffCreate, StaffOptions, StaffOut, StaffUpdate, UserTypeInfo,
)

StaffManager = permitted("staff")

router = APIRouter(prefix="/staff", tags=["admin: staff"])

MAX_STAFF = 50


def _is_owner(user: AdminUser) -> bool:
    return user.role == "admin"


def _check_permissions(actor: AdminUser, wanted: list[str], user: AdminUser | None = None) -> list[str]:
    """Known parts only, and never more than the person giving them has themselves. `user`: whose ticks are changed."""
    unknown = [p for p in wanted if p not in ALL_PERMISSIONS]
    if unknown:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"Unknown part: {unknown[0]}.")
    chosen = clean_permissions(wanted)
    if not _is_owner(actor):
        extra = [p for p in chosen if p not in actor.granted]
        if extra:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="You cannot give access that your own account does not have.")
        if OWNER_GIVES & set(chosen) != OWNER_GIVES & set(user.granted if user else []):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only an owner can decide who may cancel bills.")
    return chosen


async def _person(db: DB, staff_id: int, actor: AdminUser) -> AdminUser:
    user = await db.get(AdminUser, staff_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Account not found.")
    if _is_owner(user) and not _is_owner(actor):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only an owner can change an owner account.")
    return user


@router.get("/options", response_model=StaffOptions)
async def options(admin: StaffManager):
    """The ticks and the account types shown in the Add person form."""
    return StaffOptions(
        groups=[PermissionGroup(group=g, items=[PermissionItem(key=k, label=label, hint=hint) for k, label, hint in items])
                for g, items in PERMISSION_GROUPS],
        types=[UserTypeInfo(key=k, label=t["label"], access=t["access"], permissions=t["permissions"])
               for k, t in USER_TYPES.items() if k != "owner" or _is_owner(admin)],
        can_grant=[p for p in admin.granted if _is_owner(admin) or p not in OWNER_GIVES],
        can_add_owner=_is_owner(admin),
    )


@router.get("", response_model=list[StaffOut])
async def list_staff(admin: StaffManager, db: DB):
    return (await db.scalars(select(AdminUser).order_by(AdminUser.role, AdminUser.full_name, AdminUser.id))).all()


@router.post("", response_model=StaffOut, status_code=status.HTTP_201_CREATED)
async def create_staff(data: StaffCreate, admin: StaffManager, db: DB):
    if await db.scalar(select(func.count()).select_from(AdminUser).where(AdminUser.role == "staff")) >= MAX_STAFF:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"You can have at most {MAX_STAFF} staff accounts.")
    exists = await db.scalar(select(AdminUser.id).where(func.lower(AdminUser.email) == data.email.lower()))
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Someone already uses this email.")
    if data.user_type == "owner":
        if not _is_owner(admin):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only an owner can add another owner.")
        role, permissions = "admin", None  # an owner always has every part
    else:
        role = "staff"
        wanted = data.permissions if data.permissions is not None else USER_TYPES[data.user_type]["permissions"]
        permissions = _check_permissions(admin, wanted)
    user = AdminUser(
        email=data.email.lower(), full_name=data.full_name.strip(), role=role, user_type=data.user_type, permissions=permissions,
        password_hash=await run_in_threadpool(hash_password, data.password),
    )
    db.add(user)
    await db.commit()
    return user


@router.patch("/{staff_id}", response_model=StaffOut)
async def update_staff(staff_id: int, data: StaffUpdate, admin: StaffManager, db: DB):
    user = await _person(db, staff_id, admin)
    me = user.id == admin.id
    if data.full_name is not None:
        user.full_name = data.full_name.strip()
    if data.is_active is not None:
        if me and not data.is_active:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="You cannot pause your own account.")
        user.is_active = data.is_active
    if data.user_type is not None and data.user_type != user.user_type:
        if _is_owner(user) or data.user_type == "owner":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="An owner cannot be changed to another type, and nobody becomes an owner later. Add a new owner instead.")
        if me:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="You cannot change your own access.")
        user.user_type = data.user_type
        if data.permissions is None:  # a new type brings that type's usual ticks
            user.permissions = _check_permissions(admin, USER_TYPES[data.user_type]["permissions"], user)
    if data.permissions is not None:
        if _is_owner(user):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="An owner always has every part.")
        if me:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="You cannot change your own access.")
        user.permissions = _check_permissions(admin, data.permissions, user)
    if data.password is not None:
        if not me and not _is_owner(admin) and OWNER_GIVES & set(user.granted):  # or they could log in as that person
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only an owner can set the password of someone who may cancel bills.")
        user.password_hash = await run_in_threadpool(hash_password, data.password)
        user.password_changed_at = datetime.now(UTC)  # logs them out everywhere
    await db.commit()
    return user


@router.delete("/{staff_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_staff(staff_id: int, admin: StaffManager, db: DB):
    user = await _person(db, staff_id, admin)
    if user.id == admin.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="You cannot delete your own account.")
    await db.delete(user)
    await db.commit()
