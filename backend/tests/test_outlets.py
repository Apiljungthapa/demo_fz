"""Several restaurants and cafes in one hotel: own name on the bill, one PAN, one series of bill numbers."""
from tests.test_kitchen import OPS, bill, board, dishes, put, send  # noqa: F401  (dishes is a fixture)
from tests.test_operations import add_units, make_room
from tests.test_permissions import add, sign_in


def finish(client, h, oid, dish):
    put(client, h, oid, dish)
    send(client, h, oid)
    total = client.get(f"{OPS}/orders/{oid}", headers=h).json()["total"]
    res = client.post(f"{OPS}/orders/{oid}/pay", headers=h, json={"payments": [{"method": "cash", "amount": total}]})
    assert res.status_code == 200, res.text
    return res.json()


def test_bills_of_two_cafes(client, admin_headers, dishes):  # noqa: F811
    h, momo = admin_headers, dishes[0]

    def new(name, expect=200):
        res = client.post(f"{OPS}/outlets", headers=h, json={"name": name})
        assert res.status_code == expect, res.text
        return res.json().get("id")
    roof, garden = new(" Rooftop Cafe "), new("Garden Cafe")
    new("rooftop cafe", 400), new("  ", 400), new("x" * 101, 422)
    t1 = client.post(f"{OPS}/tables", headers=h, json={"name": "R1", "outlet_id": roof}).json()["id"]
    t2 = client.post(f"{OPS}/tables", headers=h, json={"name": "G1", "outlet_id": garden}).json()["id"]
    t3 = client.post(f"{OPS}/tables", headers=h, json={"name": "H1"}).json()["id"]
    assert client.post(f"{OPS}/tables", headers=h, json={"name": "X", "outlet_id": 999}).status_code == 400

    add(client, h, "waiter")
    w = sign_in(client, "waiter")
    assert [x["name"] for x in client.get(f"{OPS}/outlets", headers=w).json()] == ["Rooftop Cafe", "Garden Cafe"]
    assert client.post(f"{OPS}/outlets", headers=w, json={"name": "Mine"}).status_code == 403
    assert client.post(f"{OPS}/orders", headers=w, json={"kind": "takeaway", "outlet_id": 999}).status_code == 400

    # the table decides, unless a cafe is chosen; a takeaway says which; none = the hotel
    get = lambda oid: client.get(f"{OPS}/orders/{oid}", headers=w).json()  # noqa: E731
    a, b, c, d = bill(client, w, table_id=t1), bill(client, w, kind="takeaway", outlet_id=garden), bill(client, w), bill(client, w, table_id=t3, outlet_id=roof)
    assert [get(x)["outlet_name"] for x in (a, b, c, d)] == ["Rooftop Cafe", "Garden Cafe", "", "Rooftop Cafe"]
    assert get(a)["created_by_name"] and "@" not in get(a)["created_by_name"]

    def edit(oid, **body):
        res = client.patch(f"{OPS}/orders/{oid}", headers=w, json=body)
        assert res.status_code == 200, res.text
        return res.json()["outlet_name"]
    assert edit(a, table_id=t2) == "Garden Cafe" and edit(a, note="hi") == "Garden Cafe"
    assert edit(a, outlet_id=None) == "" and edit(a, outlet_id=roof) == "Rooftop Cafe"

    # renamed while open: the new name; one series of bill numbers whatever the cafe
    w_done = finish(client, w, b, momo)
    assert client.put(f"{OPS}/outlets/{garden}", headers=h, json={"name": "Lake Cafe"}).status_code == 200
    assert client.put(f"{OPS}/outlets/{roof}", headers=h, json={"name": "Sky Cafe"}).status_code == 200
    assert client.put(f"{OPS}/outlets/{roof}", headers=h, json={"name": "Lake cafe"}).status_code == 400
    put(client, w, d, momo)
    send(client, w, d)
    assert board(client, h)[-1]["outlet_name"] == "Sky Cafe"
    done = [w_done, finish(client, w, a, momo), finish(client, w, c, momo)]
    assert [x["outlet_name"] for x in done] == ["Garden Cafe", "Sky Cafe", ""] and get(b)["outlet_name"] == "Garden Cafe"
    numbers = [int(x["bill_no"].split("-")[-1]) for x in done]
    assert numbers == [numbers[0], numbers[0] + 1, numbers[0] + 2]
    assert client.patch(f"{OPS}/orders/{b}", headers=w, json={"outlet_id": roof}).status_code == 400  # finished bills do not change

    rep = client.get(f"{OPS}/reports/sales", headers=h).json()
    assert {r["name"]: (r["bills"], r["amount"]) for r in rep["by_outlet"]} == {"Lake Cafe": (1, done[0]["total"]), "Sky Cafe": (1, done[1]["total"]), "": (1, done[2]["total"])}  # by the present name
    assert [r["outlet"] for r in client.get(f"{OPS}/reports/sales-book", headers=h).json()] == ["Garden Cafe", "Sky Cafe", ""]

    # deleting: not with an open bill; afterwards its table is the hotel's and old bills keep the name
    assert client.delete(f"{OPS}/outlets/{roof}", headers=h).status_code == 400
    assert client.post(f"{OPS}/orders/{d}/void", headers=h, json={"reason": "left"}).status_code == 200
    assert client.delete(f"{OPS}/outlets/{roof}", headers=h).status_code == 200
    assert get(a)["outlet_name"] == "Sky Cafe" and get(bill(client, w, table_id=t1))["outlet_name"] == ""
    assert client.put(f"{OPS}/tables/{t2}", headers=h, json={"name": "G2", "seats": 2}).json()["outlet_id"] == garden


def test_cafe_bill_on_a_room_bill(client, admin_headers, dishes, db):  # noqa: F811
    h = admin_headers
    [unit] = add_units(client, h, make_room(db, quantity=1), "101")
    stay = client.post(f"{OPS}/stays", headers=h, json={"room_id": unit, "guest_name": "Guest", "nights": 1}).json()
    cafe = client.post(f"{OPS}/outlets", headers=h, json={"name": "Pool Bar"}).json()["id"]
    oid = bill(client, h, kind="takeaway", outlet_id=cafe)
    put(client, h, oid, dishes[0])
    send(client, h, oid)
    assert client.post(f"{OPS}/orders/{oid}/charge-room", headers=h, json={"stay_id": stay["id"]}).status_code == 200
    got = client.get(f"{OPS}/stays/{stay['id']}", headers=h).json()
    assert got["bill"]["restaurant_orders"][0]["outlet_name"] == "Pool Bar" and got["created_by_name"]


def test_reports_for_one_cafe_and_for_the_whole_hotel(client, admin_headers, dishes, db):  # noqa: F811
    h, (momo, juice) = admin_headers, dishes
    choices = lambda: [c["key"] for c in client.get(f"{OPS}/reports/outlets", headers=h).json()]  # noqa: E731
    assert choices() == []  # one restaurant: nothing to choose
    roof, garden = (client.post(f"{OPS}/outlets", headers=h, json={"name": n}).json()["id"] for n in ("Rooftop", "Garden"))
    for path, name in (("stock-categories", "Test goods"), ("units", "test-kg")):
        client.post(f"{OPS}/{path}", headers=h, json={"name": name})
    flour = client.post(f"{OPS}/inventory", headers=h, json={"name": "Flour", "unit": "test-kg", "category": "Test goods", "opening_stock": 10, "cost": 80})
    assert flour.status_code == 200, flour.text
    assert client.put(f"{OPS}/menu/items/{momo}/recipe", headers=h, json={"recipe": [{"inv_item_id": flour.json()["id"], "qty": 0.5}]}).status_code == 200

    done = {str(roof): finish(client, h, bill(client, h, kind="takeaway", outlet_id=roof), momo),
            str(garden): finish(client, h, bill(client, h, kind="takeaway", outlet_id=garden), juice),
            "hotel": finish(client, h, bill(client, h), momo)}
    # the Rooftop also puts one on a room; that guest checks out and pays it with the room
    [unit] = add_units(client, h, make_room(db, quantity=1), "101")
    sid = client.post(f"{OPS}/stays", headers=h, json={"room_id": unit, "guest_name": "Guest", "nights": 1}).json()["id"]
    oid = bill(client, h, kind="takeaway", outlet_id=roof)
    put(client, h, oid, momo)
    send(client, h, oid)
    on_room = client.post(f"{OPS}/orders/{oid}/charge-room", headers=h, json={"stay_id": sid}).json()["total"]
    due = client.get(f"{OPS}/stays/{sid}", headers=h, params={"final": True}).json()["bill"]["due"]
    assert client.post(f"{OPS}/stays/{sid}/checkout", headers=h, json={"payments": [{"method": "cash", "amount": due}]}).status_code == 200
    still_open = bill(client, h, kind="takeaway", outlet_id=garden)
    put(client, h, still_open, juice)

    def get(path, outlet=None):
        res = client.get(f"{OPS}/{path}", headers=h, params={"outlet": outlet} if outlet else {})
        assert res.status_code == 200, res.text
        return res.json()
    assert choices() == ["hotel", str(roof), str(garden)]
    whole = get("reports/sales")
    parts = {k: get("reports/sales", k) for k in done}
    for k, p in parts.items():
        assert p["totals"]["rooms"] == 0 and p["days"][0]["total"] == p["totals"]["total"]
        assert sum(m["amount"] for m in p["by_method"]) == done[k]["total"]
        assert round(p["totals"]["total"] - p["on_room"]["amount"], 2) == done[k]["total"]  # sold = paid here + on a room
    assert parts[str(roof)]["on_room"] == {"count": 1, "amount": on_room} and parts[str(roof)]["totals"]["bills"] == 2
    assert [i["name"] for i in parts[str(garden)]["top_items"]] == ["Lemon juice"]
    # the restaurants together, with the rooms, are the whole hotel
    assert round(sum(p["totals"]["total"] for p in parts.values()), 2) == whole["totals"]["restaurant"]
    assert whole["totals"]["total"] == round(whole["totals"]["restaurant"] + whole["totals"]["rooms"], 2) and whole["totals"]["rooms"] > 0

    books = {k: [r["bill_no"] for r in get("reports/sales-book", k)] for k in done}
    assert {k: len(v) for k, v in books.items()} == {str(roof): 2, str(garden): 1, "hotel": 1}
    assert sorted([n for v in books.values() for n in v] + [r["bill_no"] for r in get("reports/sales-book") if r["type"] == "Room"]) == sorted(r["bill_no"] for r in get("reports/sales-book"))

    used = {k: [(i["name"], i["used"], i["cost"]) for i in get("reports/stock", k)["items"]] for k in done}
    assert used == {str(roof): [("Flour", 1.0, 80.0)], str(garden): [], "hotel": [("Flour", 0.5, 40.0)]}
    assert next(i["used"] for i in get("reports/stock")["items"] if i["name"] == "Flour") == 1.5

    dash = {k: get("dashboard", k) for k in done}
    assert {k: d["today"]["total"] for k, d in dash.items()} == {k: p["totals"]["total"] for k, p in parts.items()}
    assert [dash[k]["open_orders"]["count"] for k in done] == [0, 1, 0] and get("dashboard")["open_orders"]["count"] == 1
    assert get("dashboard")["today"] == {k: whole["totals"][k] for k in ("restaurant", "rooms", "total")}
    assert {r["name"] for r in get("dashboard")["by_outlet"]} == {"Rooftop", "Garden", ""}

    # deleted: its figures can still be read
    assert client.delete(f"{OPS}/outlets/{roof}", headers=h).status_code == 200
    assert choices() == ["hotel", str(garden), "old:Rooftop"]
    assert get("reports/sales", "old:Rooftop")["totals"] == parts[str(roof)]["totals"]
    for bad in (str(roof), "abc", "9" * 30):
        assert client.get(f"{OPS}/reports/sales", headers=h, params={"outlet": bad}).status_code == 400
