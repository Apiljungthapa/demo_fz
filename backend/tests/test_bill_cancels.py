"""Cancelling bills: staff ask, only the admin decides; numbers, sales, refunds and stock stay right."""
import pytest

from app.models import AuditLog, InvItem, PosPayment
from tests.conftest import make_room
from tests.test_operations import OPS, add_units, make_dish, stock_item

URL = f"{OPS}/bill-cancels"


@pytest.fixture
def shop(client, admin_headers, staff_headers, db):
    dish = make_dish(db, price=250)
    flour = stock_item(client, staff_headers)
    client.put(f"{OPS}/menu/items/{dish.id}/recipe", headers=staff_headers, json={"recipe": [{"inv_item_id": flour["id"], "qty": 0.5}]})

    class Shop:
        def post(self, path, body=None, who=staff_headers, expect=200):
            r = client.post(f"{OPS}{path}", headers=who, json=body or {})
            assert r.status_code == expect, r.text
            return r.json()

        def get(self, path, who=staff_headers, **params):
            r = client.get(f"{OPS}{path}", headers=who, params=params)
            assert r.status_code == 200, r.text
            return r.json()

        def open(self, qty=2, kot=True):
            oid = self.post("/orders", {"kind": "takeaway"})["id"]
            o = self.post(f"/orders/{oid}/items", {"menu_item_id": dish.id, "qty": qty})
            return self.post(f"/orders/{oid}/kot")["order"] if kot else o

        def paid(self, qty=2, split=False):
            o = self.open(qty)
            pays = [{"method": "cash", "amount": 100}, {"method": "esewa", "amount": round(o["total"] - 100, 2)}] if split else [{"method": "cash", "amount": o["total"]}]
            return self.post(f"/orders/{o['id']}/pay", {"payments": pays})

        def ask(self, kind, ref, who=staff_headers, expect=200, **kw):
            return self.post("/bill-cancels", {"kind": kind, "id": ref, "reason": "Wrong order", **kw}, who, expect)

        def stock(self):
            db.expire_all()
            return db.get(InvItem, flour["id"]).stock

        def stay(self):
            room = make_room(db, quantity=1)
            unit = add_units(client, admin_headers, room, "101")[0]
            return self.post("/stays", {"room_id": unit, "guest_name": "Asha", "nights": 1, "advance": {"method": "cash", "amount": 500}})

    s = Shop()
    s.admin, s.staff = admin_headers, staff_headers
    return s


def test_staff_ask_and_only_the_admin_decides(client, shop):
    o = shop.paid()
    shop.post("/bill-cancels", {"kind": "order", "id": o["id"], "reason": " "}, expect=400)
    req = shop.ask("order", o["id"])
    assert req["status"] == "pending" and req["amount"] == o["total"] and req["bill_no"] == o["bill_no"]
    now = shop.get(f"/orders/{o['id']}")
    assert now["status"] == "paid" and now["cancel_requested"] is True  # nothing happened yet
    shop.ask("order", o["id"], expect=400)  # asked once
    assert shop.get("/bill-cancels/waiting", shop.admin)["count"] == 1
    for answer in ("approve", "reject"):
        shop.post(f"/bill-cancels/{req['id']}/{answer}", expect=403)
    assert shop.get("/bill-cancels")["can_approve"] is False

    done = shop.post(f"/bill-cancels/{req['id']}/approve", {"note": "ok"}, shop.admin)
    assert (done["status"], done["refund"], done["requested_name"], done["decided_name"]) == ("approved", o["total"], "Front desk", "Owner")
    now = shop.get(f"/orders/{o['id']}")
    assert now["status"] == "void" and now["bill_no"] == o["bill_no"] and now["cancel_requested"] is False and now["total"] == o["total"]
    shop.post(f"/bill-cancels/{req['id']}/approve", {}, shop.admin, 400)  # answered once
    shop.ask("order", o["id"], shop.admin, 400)  # and never cancelled twice


def test_a_manager_cannot_approve(client, shop, admin_headers):
    from tests.test_kitchen import add, sign_in
    add(client, admin_headers, "manager")
    m = sign_in(client, "manager")
    req = shop.ask("order", shop.paid()["id"], m)
    assert req["status"] == "pending"
    shop.post(f"/bill-cancels/{req['id']}/approve", {}, m, 403)


def test_sales_register_and_money_after_a_cancelled_bill(shop, db):
    keep, gone = shop.paid(1), shop.paid(2, split=True)
    assert shop.stock() == 8.5
    shop.ask("order", gone["id"], shop.admin)  # the admin's own is carried out at once
    rep = shop.get("/reports/sales", shop.admin)
    assert rep["totals"]["restaurant"] == keep["total"] and rep["totals"]["bills"] == 1 and rep["totals"]["vat"] == keep["vat"]
    assert {m["method"]: m["amount"] for m in rep["by_method"]} == {"cash": keep["total"], "esewa": 0}
    book = {r["bill_no"]: r for r in shop.get("/reports/sales-book", shop.admin)}
    assert book[gone["bill_no"]]["cancelled"] and book[gone["bill_no"]]["total"] == 0 and book[gone["bill_no"]]["cancelled_total"] == gone["total"]
    assert not book[keep["bill_no"]]["cancelled"] and sum(r["total"] for r in book.values()) == keep["total"]
    assert sorted(p.amount for p in db.query(PosPayment).filter_by(ref_id=gone["id"], kind="refund")) == sorted(-p["amount"] for p in gone["payments"])
    assert shop.stock() == 8.5  # the food was made
    assert shop.paid(1)["bill_no"] > gone["bill_no"]  # its number is never used again
    assert "bill.cancel" in [a.action for a in db.query(AuditLog)]


def test_stock_comes_back_only_when_the_admin_says_so(shop):
    o = shop.paid(4)
    assert shop.stock() == 8
    req = shop.ask("order", o["id"], restock=True)  # staff cannot decide it
    assert shop.stock() == 8
    assert shop.post(f"/bill-cancels/{req['id']}/approve", {"restock": True}, shop.admin)["restocked"] is True
    assert shop.stock() == 10


def test_an_open_bill_is_locked_while_it_waits(client, shop):
    o = shop.open()
    url = f"/orders/{o['id']}"
    r = shop.post(f"{url}/void", {"reason": "Guest left"})
    assert r["status"] == "open" and r["cancel_requested"] is True
    pay = {"payments": [{"method": "cash", "amount": o["total"]}]}
    shop.post(f"{url}/pay", pay, expect=400)
    shop.post(f"{url}/items", {"menu_item_id": o["items"][0]["menu_item_id"]}, expect=400)
    assert client.delete(f"{OPS}{url}/items/{o['items'][0]['id']}", headers=shop.staff).status_code == 400
    # taken back: it can be paid
    [req] = shop.get("/bill-cancels")["pending"]
    shop.post(f"/bill-cancels/{req['id']}/withdraw")
    assert shop.post(f"{url}/pay", pay)["status"] == "paid"

    # rejected: goes on as before
    o = shop.open()
    req = shop.ask("order", o["id"])
    shop.post(f"/bill-cancels/{req['id']}/reject", {"note": "Guest must pay"}, shop.admin)
    assert shop.get(f"/orders/{o['id']}")["cancel_requested"] is False
    assert shop.get("/bill-cancels")["done"][0]["decision_note"] == "Guest must pay"

    # approved: the table is free, the kitchen stops, no number and no money
    req = shop.ask("order", o["id"])
    done = shop.post(f"/bill-cancels/{req['id']}/approve", {"restock": True}, shop.admin)
    now = shop.get(f"/orders/{o['id']}")
    assert done["refund"] == 0 and done["restocked"] is False and now["status"] == "void" and now["bill_no"] is None
    assert not any(k["live"] for k in now["kots"]) and shop.stock() == 9  # only the paid one used stock


def test_taking_every_dish_off_is_no_way_around_the_admin(client, shop):
    for kot, status in ((True, "open"), (False, "void")):  # what the kitchen never heard of is just a mistake
        o = shop.open(kot=kot)
        assert client.delete(f"{OPS}/orders/{o['id']}/items/{o['items'][0]['id']}", headers=shop.staff).status_code == 200
        assert shop.post(f"/orders/{o['id']}/void", {"reason": "mistake"})["status"] == status


def test_a_restaurant_bill_on_a_room(shop):
    st = shop.stay()
    o = shop.open()
    shop.post(f"/orders/{o['id']}/charge-room", {"stay_id": st["id"]})
    before = shop.get(f"/stays/{st['id']}")["bill"]
    assert before["restaurant_total"] == o["total"]
    req = shop.ask("order", o["id"])
    due = shop.get(f"/stays/{st['id']}", final=True)["bill"]["due"]
    shop.post(f"/stays/{st['id']}/checkout", {"payments": [{"method": "cash", "amount": due}]}, expect=400)  # the answer decides the amount
    shop.post(f"/bill-cancels/{req['id']}/approve", {}, shop.admin)
    after = shop.get(f"/stays/{st['id']}", final=True)["bill"]
    assert after["restaurant_total"] == 0 and round(due - after["due"], 2) == o["total"]
    shop.post(f"/stays/{st['id']}/checkout", {"payments": [{"method": "cash", "amount": after["due"]}]})


def test_a_room_bill_is_cancelled_with_its_restaurant_bills(shop, db):
    st = shop.stay()
    shop.ask("stay", st["id"], expect=400)  # still in the room: no final bill
    o = shop.open()
    shop.post(f"/orders/{o['id']}/charge-room", {"stay_id": st["id"]})
    due = shop.get(f"/stays/{st['id']}", final=True)["bill"]["due"]
    out = shop.post(f"/stays/{st['id']}/checkout", {"payments": [{"method": "fonepay", "amount": due}]})
    grand = out["bill"]["grand_total"]
    shop.ask("order", o["id"], expect=400)  # part of the settled room bill
    found = shop.get("/bill-cancels/find", bill_no=out["bill_no"].lower())
    assert found["amount"] == grand and found["paid"] == grand and len(found["with_bills"]) == 1 and not found["blocked"]
    occupied = [d["occupied"] for d in shop.get("/reports/occupancy", shop.admin)["days"]]

    req = shop.ask("stay", st["id"])
    done = shop.post(f"/bill-cancels/{req['id']}/approve", {}, shop.admin)
    assert done["refund"] == grand
    now = shop.get(f"/stays/{st['id']}")
    assert now["status"] == "cancelled" and now["bill_no"] == out["bill_no"] and now["checkout_at"] == out["checkout_at"]
    assert now["bill"]["grand_total"] == grand and now["bill"]["due"] == 0 and now["bill"]["restaurant_total"] == o["total"]
    assert shop.get(f"/orders/{o['id']}")["status"] == "void"
    rep = shop.get("/reports/sales", shop.admin)
    assert rep["totals"]["total"] == 0 and sum(m["amount"] for m in rep["by_method"]) == 0
    assert [r["cancelled"] for r in shop.get("/reports/sales-book", shop.admin)] == [True, True]
    assert [d["occupied"] for d in shop.get("/reports/occupancy", shop.admin)["days"]] == occupied  # the guest did sleep here
    assert sum(p.amount for p in db.query(PosPayment)) == 0
    assert {r["bill_no"]: r["with_bill"] for r in shop.get("/bill-cancels")["done"]}[found["with_bills"][0]] == out["bill_no"]


def test_who_sees_and_asks_what(client, shop, admin_headers):
    from tests.test_kitchen import add, sign_in
    add(client, admin_headers, "waiter")
    w = sign_in(client, "waiter")
    st = shop.stay()
    due = shop.get(f"/stays/{st['id']}", final=True)["bill"]["due"]
    out = shop.post(f"/stays/{st['id']}/checkout", {"payments": [{"method": "cash", "amount": due}]})
    shop.ask("stay", st["id"], w, 403)
    assert client.get(f"{URL}/find", headers=w, params={"bill_no": out["bill_no"]}).status_code == 404
    req = shop.ask("stay", st["id"])
    assert shop.get("/bill-cancels", w)["pending"] == [] and len(shop.get("/bill-cancels")["pending"]) == 1
    shop.post(f"/bill-cancels/{req['id']}/withdraw", who=w, expect=403)


def test_the_owner_lets_somebody_cancel_bills(client, shop, admin_headers):
    from tests.test_kitchen import add, sign_in
    from tests.test_permissions import STAFF
    waiter, _ = add(client, admin_headers, "waiter"), add(client, admin_headers, "manager")
    waiter = next(p for p in client.get(STAFF, headers=admin_headers).json() if p["user_type"] == "waiter")
    url, ticks = f"{STAFF}/{waiter['id']}", {"permissions": ["pos", "cancelbills", "account"]}
    m = sign_in(client, "manager")
    assert "cancelbills" not in client.get(f"{STAFF}/options", headers=m).json()["can_grant"]
    assert client.patch(url, headers=m, json=ticks).status_code == 403  # a manager cannot give it
    assert client.patch(url, headers=admin_headers, json=ticks).status_code == 200
    assert client.patch(url, headers=m, json={"permissions": ["pos", "account"]}).status_code == 403  # nor take it away
    assert client.patch(url, headers=m, json={"password": "another-pass-2026"}).status_code == 403

    w = sign_in(client, "waiter")
    asked = shop.ask("order", shop.paid()["id"])
    assert shop.post(f"/bill-cancels/{asked['id']}/approve", {}, w)["status"] == "approved"
    assert shop.ask("order", shop.paid()["id"], w)["status"] == "approved"  # their own, at once
    client.patch(url, headers=admin_headers, json={"permissions": ["pos", "account"]})
    assert shop.ask("order", shop.paid()["id"], w)["status"] == "pending"  # taken away: works at once
