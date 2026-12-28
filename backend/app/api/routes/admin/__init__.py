from fastapi import APIRouter, Depends

from app.api.deps import audit_admin_action

from app.api.routes.admin import alerts, audit, auth, biometric, bookings, dashboard, gallery, menu, prices, rooms, staff

router = APIRouter(prefix="/admin")
router.include_router(auth.router)
router.include_router(dashboard.router, dependencies=[Depends(audit_admin_action)])
router.include_router(bookings.router, dependencies=[Depends(audit_admin_action)])
router.include_router(rooms.router, dependencies=[Depends(audit_admin_action)])
router.include_router(prices.router, dependencies=[Depends(audit_admin_action)])
router.include_router(gallery.router, dependencies=[Depends(audit_admin_action)])
router.include_router(menu.router, dependencies=[Depends(audit_admin_action)])
router.include_router(staff.router, dependencies=[Depends(audit_admin_action)])
router.include_router(biometric.router, dependencies=[Depends(audit_admin_action)])
router.include_router(alerts.router)
router.include_router(audit.router)
