"""Kitchen order tickets: from the bill to the kitchen, back as ready food, and on to payment."""
import pytest

from app.models import MenuCategory, MenuItem
from tests.test_operations import add_units, make_room
from tests.test_permissions import add, sign_in

OPS = "/api/admin/pos"


@pytest.fixture
def dishes(db):
    cat = MenuCategory(title="Food", sort_order=1)
    db.add(cat)
    db.flush()
    momo = MenuItem(category_id=cat.id, name="Momo", price=200, is_available=True)
    juice = MenuItem(category_id=cat.id, name="Lemon juice", price=50, is_available=True)
    db.add_all([momo, juice])
    db.commit()
    return momo.id, juice.id


def bill(client, h, **body):
    return client.post(f"{OPS}/orders", headers=h, json=body or {"kind": "takeaway"}).json()["id"]


def put(client, h, oid, dish, qty=1, note=""):
    res = client.post(f"{OPS}/orders/{oid}/items", headers=h, json={"menu_item_id": dish, "qty": qty, "note": note})
    assert res.status_code == 200, res.text
    return res.json()["items"][-1]["id"]


def send(client, h, oid, expect=200):
    res = client.post(f"{OPS}/orders/{oid}/kot", headers=h)
    assert res.status_code == expect, res.text
    return res.json()


def board(client, h, view="active"):
    return client.get(f"{OPS}/kitchen/tickets", headers=h, params={"view": view}).json()


def move(client, h, kid, status):
    return client.put(f"{OPS}/kitchen/tickets/{kid}/status", headers=h, json={"status": status}).status_code


def names(ticket):
    return [(ln["name"], ln["qty"], ln["cancelled_qty"]) for ln in ticket["lines"]]


def test_from_bill_to_kitchen_to_payment(client, admin_headers, dishes):
    add(client, admin_headers, "waiter")
    add(client, admin_headers, "kitchen")
    tid = client.post(f"{OPS}/tables", headers=admin_headers, json={"name": "T1"}).json()["id"]
    momo, juice = dishes
    waiter = sign_in(client, "waiter")
    oid = bill(client, waiter, table_id=tid)
    send(client, waiter, oid, expect=400)  # nothing on the bill
    put(client, waiter, oid, momo, 2, "less spicy")
    first = send(client, waiter, oid)
    assert first["order"]["items"][0]["kot_qty"] == 2
    send(client, waiter, oid, expect=400)  # tapping twice does not cook it twice

    # a second round: only what is new goes on the second ticket
    put(client, waiter, oid, momo, 1, "less spicy")
    put(client, waiter, oid, juice)
    send(client, waiter, oid)

    # the cook, who has no access to bills, sees both, oldest first, and no prices
    cook = sign_in(client, "kitchen")
    assert client.get(f"{OPS}/orders", headers=cook).status_code == 403
    a, b = board(client, cook)
    assert (a["number"], names(a), a["lines"][0]["note"], a["table_name"]) == (1, [("Momo", 2, 0)], "less spicy", "T1")
    assert (b["number"], names(b)) == (2, [("Momo", 1, 0), ("Lemon juice", 1, 0)])
    assert "price" not in str(a) and "total" not in str(a)
    assert move(client, cook, a["id"], "cooking") == 200 and move(client, cook, a["id"], "ready") == 200

    waiter = sign_in(client, "waiter")
    assert client.get(f"{OPS}/kitchen/tickets", headers=waiter).status_code == 403
    assert client.get(f"{OPS}/tables", headers=waiter).json()[0]["order"]["ready"] == 1
    assert move(client, waiter, b["id"], "ready") == 403  # only the kitchen says food is ready
    assert move(client, waiter, a["id"], "served") == 200

    total = client.get(f"{OPS}/orders/{oid}", headers=waiter).json()["total"]
    paid = client.post(f"{OPS}/orders/{oid}/pay", headers=waiter, json={"payments": [{"method": "cash", "amount": total}]})
    assert paid.status_code == 200 and paid.json()["status"] == "paid"
    send(client, waiter, oid, expect=400)
    cook = sign_in(client, "kitchen")
    assert [(t["id"], t["bill_status"]) for t in board(client, cook)] == [(b["id"], "paid")]  # still to be cooked
    assert move(client, cook, b["id"], "served") == 200
    assert board(client, cook) == []
    second, done = board(client, cook, "today")
    assert done["created_at"] <= done["cooking_at"] <= done["ready_at"] <= done["served_at"]
    assert second["cooking_at"] is None  # that step was skipped: no made-up time


def test_going_back_a_step_clears_the_later_times(client, admin_headers, dishes):
    oid = bill(client, admin_headers)
    put(client, admin_headers, oid, dishes[0])
    kid = send(client, admin_headers, oid)["kot_id"]
    move(client, admin_headers, kid, "cooking")
    started = board(client, admin_headers)[0]["cooking_at"]
    move(client, admin_headers, kid, "ready")
    move(client, admin_headers, kid, "cooking")
    [t] = board(client, admin_headers)
    assert started and t["cooking_at"] == started and t["ready_at"] is None
    move(client, admin_headers, kid, "new")
    assert board(client, admin_headers)[0]["cooking_at"] is None


def test_dishes_taken_off_after_sending_are_cancelled_in_the_kitchen(client, admin_headers, dishes):
    momo, juice = dishes
    oid = bill(client, admin_headers)
    item = put(client, admin_headers, oid, momo, 3)
    drink = put(client, admin_headers, oid, juice)
    kid = send(client, admin_headers, oid)["kot_id"]
    client.patch(f"{OPS}/orders/{oid}/items/{item}", headers=admin_headers, json={"qty": 2, "note": "no onion"})
    [t] = board(client, admin_headers)
    assert names(t) == [("Momo", 2, 1), ("Lemon juice", 1, 0)] and t["lines"][0]["note"] == "no onion"
    # ordered again: that one is new for the kitchen
    client.patch(f"{OPS}/orders/{oid}/items/{item}", headers=admin_headers, json={"qty": 4})
    send(client, admin_headers, oid)
    assert names(board(client, admin_headers)[1]) == [("Momo", 2, 0)]

    assert move(client, admin_headers, kid, "cancelled") == 400  # there is still food on it
    client.delete(f"{OPS}/orders/{oid}/items/{drink}", headers=admin_headers)
    assert client.post(f"{OPS}/orders/{oid}/void", headers=admin_headers, json={"reason": "left"}).status_code == 200
    tickets = board(client, admin_headers)
    assert len(tickets) == 2 and not any(t["live"] for t in tickets)  # the cook still sees that it was cancelled
    assert move(client, admin_headers, kid, "ready") == 400
    assert move(client, admin_headers, kid, "cancelled") == 200 and len(board(client, admin_headers)) == 1
    log = client.get("/api/admin/audit", headers=admin_headers, params={"page_size": 50}).json()["items"]
    assert any(i["action"] == "kitchen.cancel" for i in log)


def test_only_a_manager_takes_prepared_food_off_the_bill(client, admin_headers, dishes):
    add(client, admin_headers, "waiter")
    oid = bill(client, admin_headers)
    item = put(client, admin_headers, oid, dishes[0], 2)
    kid = send(client, admin_headers, oid)["kot_id"]
    assert move(client, admin_headers, kid, "ready") == 200
    waiter = sign_in(client, "waiter")
    assert client.delete(f"{OPS}/orders/{oid}/items/{item}", headers=waiter).status_code == 403
    assert client.patch(f"{OPS}/orders/{oid}/items/{item}", headers=waiter, json={"qty": 1}).status_code == 403
    assert client.post(f"{OPS}/orders/{oid}/void", headers=waiter, json={}).status_code == 400  # cancelling needs a reason, and the admin
    same = client.get(f"{OPS}/orders/{oid}", headers=waiter).json()
    assert same["status"] == "open" and same["items"][0]["qty"] == 2 and same["kots"][0]["lines"][0]["qty"] == 2
    # one not sent yet can still be taken off
    client.patch(f"{OPS}/orders/{oid}/items/{item}", headers=waiter, json={"qty": 3})
    assert client.patch(f"{OPS}/orders/{oid}/items/{item}", headers=waiter, json={"qty": 2}).status_code == 200


def screen(client, h, on):
    res = client.put(f"{OPS}/settings", headers=h, json={"kitchen_screen": on})
    assert res.status_code == 200, res.text
    assert res.json()["kitchen_screen"] == on


def test_a_kitchen_without_a_screen_works_from_paper(client, admin_headers, dishes):
    add(client, admin_headers, "waiter")
    momo, juice = dishes
    t1, t2 = (client.post(f"{OPS}/tables", headers=admin_headers, json={"name": n}).json()["id"] for n in ("T1", "T2"))
    assert client.get(f"{OPS}/settings", headers=admin_headers).json()["kitchen_screen"] == "1"  # nothing changes by itself
    assert client.put(f"{OPS}/settings", headers=admin_headers, json={"kitchen_screen": "off"}).status_code == 422
    screen(client, admin_headers, "0")

    waiter = sign_in(client, "waiter")
    url = f"{OPS}/orders/{bill(client, waiter, table_id=t1)}"
    oid = int(url.split("/")[-1])
    item = put(client, waiter, oid, momo, 3)
    drink = put(client, waiter, oid, juice)
    # not sent yet: nothing for the cook to be told
    assert client.patch(f"{url}/items/{item}", headers=waiter, json={"note": "hot"}).json()["kitchen_slip"] is None
    sent = send(client, waiter, oid)
    assert [k["status"] for k in sent["order"]["kots"]] == ["printed"]
    assert client.get(f"{OPS}/tables", headers=waiter).json()[0]["order"]["ready"] == 0

    # each later change comes back as what to print
    def slip(res):
        assert res.status_code == 200, res.text
        return res.json()["kitchen_slip"]
    assert slip(client.patch(f"{url}/items/{item}", headers=waiter, json={"qty": 2}))["lines"] == [{"kind": "cancel", "kot": 1, "name": "Momo", "qty": 1, "left": 2}]
    assert slip(client.patch(f"{url}/items/{item}", headers=waiter, json={"note": "no onion"}))["lines"] == [{"kind": "note", "kot": 1, "name": "Momo", "qty": 2, "note": "no onion"}]
    assert slip(client.patch(f"{url}/items/{item}", headers=waiter, json={"note": "no onion"})) is None
    assert slip(client.patch(f"{url}/items/{item}", headers=waiter, json={"qty": 5})) is None  # more is a new ticket
    assert slip(client.patch(f"{url}/items/{item}", headers=waiter, json={"qty": 2})) is None  # was never sent
    assert slip(client.patch(url, headers=waiter, json={"note": "birthday"})) is None
    assert slip(client.patch(url, headers=waiter, json={"table_id": t2})) == {"lines": [], "moved_from": "T1"}
    assert slip(client.delete(f"{url}/items/{drink}", headers=waiter))["lines"][0]["left"] == 0
    assert [ln["qty"] for ln in slip(client.post(f"{url}/void", headers=admin_headers, json={"reason": "left"}))["lines"]] == [2]

    assert board(client, admin_headers) == []  # nothing piles up on a screen nobody looks at
    [t] = board(client, admin_headers, "today")
    assert move(client, admin_headers, t["id"], "ready") == 400
    assert t["cooking_at"] is None and t["served_at"] is None


def test_switching_the_kitchen_screen_off_and_on(client, admin_headers, dishes):
    momo, _ = dishes
    kids = []
    for status in ("new", "ready", "new"):
        oid = bill(client, admin_headers)
        item = put(client, admin_headers, oid, momo)
        kids.append(send(client, admin_headers, oid)["kot_id"])
        move(client, admin_headers, kids[-1], status)
    client.delete(f"{OPS}/orders/{oid}/items/{item}", headers=admin_headers)
    screen(client, admin_headers, "0")
    assert board(client, admin_headers) == []
    assert {t["id"]: t["status"] for t in board(client, admin_headers, "today")} == dict(zip(kids, ("printed", "served", "cancelled")))
    client.put(f"{OPS}/settings", headers=admin_headers, json={"phone": "1"})  # other settings leave it as it is

    screen(client, admin_headers, "1")
    assert board(client, admin_headers) == [] and move(client, admin_headers, kids[0], "ready") == 400  # stays a paper ticket
    put(client, admin_headers, oid, momo)
    kid = send(client, admin_headers, oid)["kot_id"]
    assert [t["id"] for t in board(client, admin_headers)] == [kid] and move(client, admin_headers, kid, "cooking") == 200


@pytest.mark.parametrize("mode", ["1", "0"])
def test_a_bill_is_not_closed_before_everything_on_it_has_a_kot(client, admin_headers, dishes, db, mode):
    screen(client, admin_headers, mode)
    [unit] = add_units(client, admin_headers, make_room(db, quantity=1), "101")
    sid = client.post(f"{OPS}/stays", headers=admin_headers, json={"room_id": unit, "guest_name": "Guest", "nights": 1}).json()["id"]

    def close(oid):
        total = client.get(f"{OPS}/orders/{oid}", headers=admin_headers).json()["total"]
        return (client.post(f"{OPS}/orders/{oid}/charge-room", headers=admin_headers, json={"stay_id": sid}),
                client.post(f"{OPS}/orders/{oid}/pay", headers=admin_headers, json={"payments": [{"method": "cash", "amount": total}]}))
    oid = bill(client, admin_headers)
    item = put(client, admin_headers, oid, dishes[0])
    assert [(r.status_code, "KOT" in r.text) for r in close(oid)] == [(400, True)] * 2
    send(client, admin_headers, oid)
    client.patch(f"{OPS}/orders/{oid}/items/{item}", headers=admin_headers, json={"qty": 3})  # two more, not sent yet
    assert [(r.status_code, "2 on this bill" in r.text) for r in close(oid)] == [(400, True)] * 2
    client.patch(f"{OPS}/orders/{oid}/items/{item}", headers=admin_headers, json={"qty": 1})  # taken off again: nothing is missing
    assert close(oid)[0].status_code == 200
