from tests.conftest import png_bytes


def test_menu_admin_and_public(client, admin_headers):
    # Needs login
    assert client.post("/api/admin/menu/categories", json={"title": "Lunch"}).status_code == 401
    assert client.get("/api/menu").json() == []

    breakfast = client.post("/api/admin/menu/categories", headers=admin_headers, json={"title": "Breakfast", "note": "Every morning"}).json()
    lunch = client.post("/api/admin/menu/categories", headers=admin_headers, json={"title": "Lunch"}).json()
    assert (breakfast["sort_order"], lunch["sort_order"]) == (0, 1)

    # An empty section is not shown to guests.
    assert client.get("/api/menu").json() == []

    def add(category, name, price, **extra):
        res = client.post("/api/admin/menu/items", headers=admin_headers,
                          json={"category_id": category["id"], "name": name, "price": price, **extra})
        assert res.status_code == 201, res.text
        return res.json()

    eggs = add(breakfast, "Eggs", 250, description="With toast")
    tea = add(breakfast, "Tea", 80)
    soup = add(lunch, "Soup", 220, is_available=False)

    menu = client.get("/api/menu").json()
    assert [c["title"] for c in menu] == ["Breakfast"]            # Lunch only has a sold-out dish
    assert [i["name"] for i in menu[0]["items"]] == ["Eggs", "Tea"]
    assert menu[0]["items"][0]["price"] == 250 and menu[0]["items"][0]["image_url"] is None

    # Photo: add, replace, remove
    res = client.post(f"/api/admin/menu/items/{eggs['id']}/image", headers=admin_headers,
                      files={"file": ("eggs.png", png_bytes(), "image/png")})
    assert res.status_code == 200, res.text
    assert res.json()["image_url"].startswith("/media/menu/")
    assert client.get(res.json()["thumb_url"]).status_code == 200
    bad = client.post(f"/api/admin/menu/items/{eggs['id']}/image", headers=admin_headers,
                      files={"file": ("x.png", b"not an image", "image/png")})
    assert bad.status_code == 422
    assert client.delete(f"/api/admin/menu/items/{eggs['id']}/image", headers=admin_headers).json()["image_url"] is None

    # Edit, make a sold-out dish available, move a dish to another section
    assert client.patch(f"/api/admin/menu/items/{tea['id']}", headers=admin_headers, json={"price": 90}).json()["price"] == 90
    client.patch(f"/api/admin/menu/items/{soup['id']}", headers=admin_headers, json={"is_available": True})
    client.patch(f"/api/admin/menu/items/{tea['id']}", headers=admin_headers, json={"category_id": lunch["id"]})
    menu = client.get("/api/menu").json()
    assert [(c["title"], [i["name"] for i in c["items"]]) for c in menu] == [("Breakfast", ["Eggs"]), ("Lunch", ["Soup", "Tea"])]

    # Reorder dishes and sections
    res = client.put(f"/api/admin/menu/categories/{lunch['id']}/items/order", headers=admin_headers, json={"ids": [tea["id"], soup["id"]]})
    assert [i["name"] for i in res.json()["items"]] == ["Tea", "Soup"]
    assert client.put(f"/api/admin/menu/categories/{lunch['id']}/items/order", headers=admin_headers, json={"ids": [tea["id"]]}).status_code == 422
    res = client.put("/api/admin/menu/categories/order", headers=admin_headers, json={"ids": [lunch["id"], breakfast["id"]]})
    assert [c["title"] for c in res.json()] == ["Lunch", "Breakfast"]

    # Validation and not-found
    assert client.post("/api/admin/menu/items", headers=admin_headers, json={"category_id": 999, "name": "X", "price": 1}).status_code == 404
    assert client.post("/api/admin/menu/items", headers=admin_headers, json={"category_id": lunch["id"], "name": "X", "price": -5}).status_code == 422
    assert client.post("/api/admin/menu/categories", headers=admin_headers, json={"title": "  "}).status_code == 422

    # Deleting a section deletes its dishes
    assert client.delete(f"/api/admin/menu/categories/{lunch['id']}", headers=admin_headers).status_code == 204
    assert [c["title"] for c in client.get("/api/admin/menu", headers=admin_headers).json()] == ["Breakfast"]
    assert client.delete(f"/api/admin/menu/items/{eggs['id']}", headers=admin_headers).status_code == 204
