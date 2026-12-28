"""Money inputs: no NaN, no Infinity, no silly sizes, whichever screen they come from."""
import json

from tests.conftest import stay
from tests.test_operations import OPS, add_units, make_room

BAD = ("NaN", "Infinity", "-Infinity")


def raw(client, method, path, headers, body: str):
    return client.request(method, path, headers={**headers, "Content-Type": "application/json"}, content=body)


def test_payments_and_prices_refuse_nan_and_infinity(client, admin_headers, db):
    room = make_room(db, quantity=1)
    [unit] = add_units(client, admin_headers, room, "101")
    walk = client.post(f"{OPS}/stays", headers=admin_headers, json={"room_id": unit, "guest_name": "Walk In", "nights": 1}).json()
    sid = walk["id"]
    for bad in BAD:
        assert raw(client, "POST", f"{OPS}/stays/{sid}/payments", admin_headers, '{"method": "cash", "amount": %s}' % bad).status_code == 422, bad
        assert raw(client, "PATCH", f"{OPS}/stays/{sid}", admin_headers, '{"rate": %s}' % bad).status_code == 422, bad
        assert raw(client, "PATCH", f"{OPS}/stays/{sid}", admin_headers, '{"discount": %s}' % bad).status_code == 422, bad
        assert raw(client, "POST", f"{OPS}/stays/{sid}/folio", admin_headers, '{"description": "x", "qty": 1, "price": %s}' % bad).status_code == 422, bad
    # nothing was stored
    st = client.get(f"{OPS}/stays/{sid}", headers=admin_headers).json()
    assert st["bill"]["paid"] == 0 and st["folio"] == []
    # silly sizes are refused too
    assert client.post(f"{OPS}/stays/{sid}/payments", headers=admin_headers, json={"method": "cash", "amount": 1e12}).status_code == 422
    assert client.post(f"{OPS}/stays/{sid}/payments", headers=admin_headers, json={"method": "cash", "amount": -5}).status_code == 422
    assert client.post(f"{OPS}/stays/{sid}/payments", headers=admin_headers, json={"method": "cash", "amount": 0}).status_code == 422
