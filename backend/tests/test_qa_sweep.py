"""Sweeps over every route: nothing in the admin API opens without a login, and each account type only gets its own parts."""
import re

import pytest

from app.main import app
from tests.test_permissions import add, sign_in

OPEN = {"/api/admin/auth/login", "/api/admin/auth/logout"}


def admin_routes():
    """Every method and path of the admin API, read from the OpenAPI description (FastAPI nests included routers)."""
    out = []
    for path, methods in app.openapi()["paths"].items():
        if path.startswith("/api/admin") and path not in OPEN:
            out += [(m.upper(), path) for m in methods if m.upper() in ("GET", "POST", "PUT", "PATCH", "DELETE")]
    return out


def fill(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


def test_every_admin_route_needs_a_login(client):
    routes = admin_routes()
    assert len(routes) > 100  # the sweep found the whole admin API
    open_ones = []
    for method, path in routes:
        res = client.request(method, fill(path), json={} if method in ("POST", "PUT", "PATCH") else None)
        if res.status_code != 401:
            open_ones.append((method, path, res.status_code))
    assert open_ones == []


# What each type may read (GET). Anything else must answer 403.
ALLOWED = {
    "waiter": {"/api/admin/auth/me", "/api/admin/pos/me", "/api/admin/pos/printers", "/api/admin/pos/settings", "/api/admin/pos/menu",
               "/api/admin/pos/tables", "/api/admin/pos/outlets", "/api/admin/pos/orders", "/api/admin/pos/orders/{oid}", "/api/admin/pos/rooms",
               "/api/admin/pos/room-types", "/api/admin/pos/stays", "/api/admin/pos/stays/{sid}",
               "/api/admin/pos/bill-cancels", "/api/admin/pos/bill-cancels/waiting", "/api/admin/pos/bill-cancels/find"},
    "store": {"/api/admin/auth/me", "/api/admin/pos/me", "/api/admin/pos/printers", "/api/admin/pos/settings", "/api/admin/pos/menu",
              "/api/admin/pos/inventory", "/api/admin/pos/stock-meta", "/api/admin/pos/reports/stock", "/api/admin/pos/purchases",
              "/api/admin/pos/inventory/{iid}/moves", "/api/admin/pos/suppliers"},
    "kitchen": {"/api/admin/auth/me", "/api/admin/pos/me", "/api/admin/pos/printers", "/api/admin/pos/settings", "/api/admin/pos/kitchen/tickets"},
}


@pytest.mark.parametrize("user_type", ["waiter", "store", "kitchen"])
def test_each_type_opens_only_its_own_parts(client, admin_headers, user_type):
    add(client, admin_headers, user_type)
    headers = sign_in(client, user_type)
    leaks = []
    gets = [path for method, path in admin_routes() if method == "GET"]
    assert len(gets) > 40
    for path in gets:
        res = client.get(fill(path), headers=headers)
        if res.status_code != 403 and path not in ALLOWED[user_type]:
            leaks.append((path, res.status_code))
    assert leaks == []
