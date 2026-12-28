"""Paying a restaurant bill or a room bill by cash, wallet, or another source that is typed in."""
import pytest

from tests.test_kitchen import OPS, bill, dishes, put, send  # noqa: F401  (dishes is a fixture)
from tests.test_operations import add_units, make_room


@pytest.fixture
def total(client, admin_headers, dishes):  # noqa: F811
    def make():
        oid = bill(client, admin_headers)
        put(client, admin_headers, oid, dishes[0])
        send(client, admin_headers, oid)
        return oid, client.get(f"{OPS}/orders/{oid}", headers=admin_headers).json()["total"]
    return make


def pay(client, h, oid, *payments):
    return client.post(f"{OPS}/orders/{oid}/pay", headers=h, json={"payments": [dict(zip(("method", "amount", "reference"), p)) for p in payments]})


def test_each_way_to_pay_reaches_the_bill_and_the_reports(client, admin_headers, total):
    amount = 0
    for method, source in (("cash", ""), ("fonepay", ""), ("esewa", ""), ("khalti", ""), ("other", " IME Pay "), ("other", "ime pay"), ("other", "Bank transfer")):
        oid, amount = total()
        res = pay(client, admin_headers, oid, (method, amount, source))
        assert res.status_code == 200, res.text
        [p] = res.json()["payments"]
        assert res.json()["status"] == "paid" and (p["method"], p["reference"], p["amount"]) == (method, source.strip(), amount)
    rows = client.get(f"{OPS}/reports/sales", headers=admin_headers).json()["by_method"]
    got = {(r["method"], r["reference"].lower()): (r["count"], r["amount"]) for r in rows}
    assert len(rows) == 6 and got["other", "ime pay"] == (2, pytest.approx(2 * amount))
    assert all(got[k] == (1, amount) for k in [("cash", ""), ("fonepay", ""), ("esewa", ""), ("khalti", ""), ("other", "bank transfer")])
    board = client.get(f"{OPS}/dashboard", headers=admin_headers).json()["collected_by_method"]
    assert set(board) == {"cash", "fonepay", "esewa", "khalti", "other"} and board["other"] == pytest.approx(3 * amount)


def test_wrong_payments_leave_the_bill_open(client, admin_headers, total):
    oid, amount = total()
    for bad in (("other", amount, ""), ("other", amount, "   "), ("other", amount, "x" * 61), ("esewa", amount - 1, ""), ("card", amount, "")):
        assert pay(client, admin_headers, oid, bad).status_code == 400, bad
    assert client.get(f"{OPS}/orders/{oid}", headers=admin_headers).json()["status"] == "open"
    assert pay(client, admin_headers, oid, ("cash", 100, ""), ("esewa", amount - 100, "")).status_code == 200


def test_room_bill_advance_and_checkout(client, admin_headers, db):
    [unit] = add_units(client, admin_headers, make_room(db, quantity=1), "101")
    guest = {"room_id": unit, "guest_name": "Wallet Guest", "nights": 1, "rate": 2000}
    assert client.post(f"{OPS}/stays", headers=admin_headers, json={**guest, "advance": {"method": "other", "amount": 100}}).status_code == 400
    res = client.post(f"{OPS}/stays", headers=admin_headers, json={**guest, "advance": {"method": "khalti", "amount": 100}})
    assert res.status_code == 200, res.text
    url = f"{OPS}/stays/{res.json()['id']}"
    assert client.post(f"{url}/payments", headers=admin_headers, json={"method": "other", "amount": 50, "reference": "ConnectIPS"}).status_code == 200
    due = client.get(url, headers=admin_headers, params={"final": True}).json()["bill"]["due"]
    out = client.post(f"{url}/checkout", headers=admin_headers, json={"payments": [{"method": "fonepay", "amount": due}]})
    assert out.status_code == 200, out.text
    assert [(p["method"], p["reference"]) for p in out.json()["bill"]["payments"]] == [("khalti", ""), ("other", "ConnectIPS"), ("fonepay", "")]
