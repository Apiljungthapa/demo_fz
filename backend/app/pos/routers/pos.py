"""Restaurant POS: menu, tables, orders, payment, charge-to-room."""
from math import floor

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, selectinload

from ..core import Actor, check_payments, get_settings, log_action, money, need, next_bill_no, now, row
from ..db import get_db
from ..models import (DiningTable, InvItem, Kot, MenuCategory, MenuItem, Order, OrderItem, Outlet, Payment, Recipe, Stay, User)
from ..services import cancel, kitchen
from ..services.billing import order_dict, order_dicts, recalc_order
from ..services.stock import consume_for_sale

router = APIRouter(tags=["pos"])


# ------------------------------------------------------------------ menu
# The menu itself (sections, dishes, prices, photos) is edited by the owner under Menu in the admin panel and is the
# same list the website shows. Here the restaurant reads it, and stock keepers set what each dish uses from stock.
def dish_stock(i: MenuItem) -> dict:
    """What one portion of the dish takes from stock, what that stock costs, and how many portions the stock still
    makes (the ingredient that runs out first decides). No recipe: stock is not touched and nothing is counted."""
    lines = [{"inv_item_id": r.inv_item_id, "qty": r.qty, "name": r.inv_item.name, "unit": r.inv_item.unit,
              "stock": r.inv_item.stock, "cost": r.inv_item.cost, "active": r.inv_item.active} for r in i.recipe]
    left = min((max(0, floor((r.inv_item.stock or 0) / r.qty + 1e-9)) for r in i.recipe), default=None)
    return {"recipe": lines, "portions_left": left, "stock_cost": money(sum(r.qty * (r.inv_item.cost or 0) for r in i.recipe)),
            "cost_known": all((r.inv_item.cost or 0) > 0 for r in i.recipe)}


@router.get("/menu")
def menu(db: Session = Depends(get_db), user: Actor = Depends(need("pos", "inventory", "settings", "menu"))):
    out = []
    dishes = selectinload(MenuCategory.items).selectinload(MenuItem.recipe).joinedload(Recipe.inv_item)
    for c in db.query(MenuCategory).options(dishes).order_by(MenuCategory.sort_order, MenuCategory.id):
        items = [
            {"id": i.id, "category_id": c.id, "name": i.name, "name_ne": i.name_ne, "price": float(i.price),
             "active": i.is_available, **dish_stock(i)}
            for i in sorted(c.items, key=lambda x: x.name)
        ]
        out.append({"id": c.id, "name": c.title, "name_ne": "", "sort": c.sort_order,
                    "items": items})
    return out


class RecipeLine(BaseModel):
    inv_item_id: int
    qty: float = Field(allow_inf_nan=False, gt=0)


class RecipeIn(BaseModel):
    recipe: list[RecipeLine]


@router.put("/menu/items/{iid}/recipe")
def item_recipe(iid: int, body: RecipeIn, db: Session = Depends(get_db), user: Actor = Depends(need("inventory", "settings", "menu"))):
    """What one portion of a dish takes from stock: one item for something sold as it is (1 bottle of Coke), or each
    ingredient of a dish (chicken, flour… for a plate of momo). Completing a bill deducts it; an empty list stops it."""
    mi = db.get(MenuItem, iid)
    if not mi:
        raise HTTPException(404, "Dish not found")
    if len({ln.inv_item_id for ln in body.recipe}) != len(body.recipe):
        raise HTTPException(400, "Each stock item can appear once in a recipe")
    mi.recipe.clear()
    db.flush()
    for ln in body.recipe:
        if not db.get(InvItem, ln.inv_item_id):
            raise HTTPException(400, "Unknown stock item in recipe")
        mi.recipe.append(Recipe(inv_item_id=ln.inv_item_id, qty=ln.qty))
    db.flush()
    db.refresh(mi)
    used = ", ".join(f"{r.inv_item.name} {r.qty:g} {r.inv_item.unit}" for r in mi.recipe) or "nothing (stock not deducted)"
    log_action(db, user, "menu.recipe", f"Set the stock used by “{mi.name}”: {used}", "menu_item", mi.id)
    db.commit()
    db.refresh(mi)
    return {"ok": True, **dish_stock(mi)}


# ------------------------------------------------------------------ the hotel's restaurants and cafes
class OutletIn(BaseModel):
    name: str = Field(max_length=100)
    name_ne: str = Field(default="", max_length=120)


def get_outlet(db: Session, oid: int | None) -> Outlet | None:
    """None = no cafe: the bill is in the hotel's own name."""
    if oid is None:
        return None
    x = db.get(Outlet, oid)
    if not x:
        raise HTTPException(400, "That restaurant no longer exists. Choose another one.")
    return x


def set_outlet(o: Order, outlet: Outlet | None) -> None:
    o.outlet_id, o.outlet_name = (outlet.id, outlet.name) if outlet else (None, "")


def outlet_name(db: Session, body: OutletIn, current: Outlet | None = None) -> str:
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Type the name of the restaurant")
    if any(x.name.casefold() == name.casefold() for x in db.query(Outlet) if x is not current):
        raise HTTPException(400, f'"{name}" is already in the list')
    return name


@router.get("/outlets")
def outlets(db: Session = Depends(get_db), user: Actor = Depends(need("pos", "settings"))):
    return [row(x) for x in db.query(Outlet).order_by(Outlet.id)]


@router.post("/outlets")
def outlet_add(body: OutletIn, db: Session = Depends(get_db), user: Actor = Depends(need("settings"))):
    x = Outlet(name=outlet_name(db, body), name_ne=body.name_ne.strip())
    db.add(x)
    db.flush()
    log_action(db, user, "outlet.add", f"Added the restaurant {x.name}", "outlet", x.id)
    db.commit()
    return row(x)


@router.put("/outlets/{xid}")
def outlet_edit(xid: int, body: OutletIn, db: Session = Depends(get_db), user: Actor = Depends(need("settings"))):
    """A new name is used on open bills too. Finished bills keep the name they were printed with."""
    x = db.get(Outlet, xid)
    if not x:
        raise HTTPException(404, "Restaurant not found")
    old, x.name, x.name_ne = x.name, outlet_name(db, body, x), body.name_ne.strip()
    db.query(Order).filter(Order.outlet_id == xid, Order.status == "open").update({"outlet_name": x.name})
    if old != x.name:
        log_action(db, user, "outlet.rename", f"Renamed the restaurant {old} to {x.name}", "outlet", xid)
    db.commit()
    return row(x)


@router.delete("/outlets/{xid}")
def outlet_delete(xid: int, db: Session = Depends(get_db), user: Actor = Depends(need("settings"))):
    """Its finished bills keep the name; its tables go back to the hotel."""
    x = db.get(Outlet, xid)
    if not x:
        raise HTTPException(404, "Restaurant not found")
    n = db.query(Order).filter(Order.outlet_id == xid, Order.status == "open").count()
    if n:
        raise HTTPException(400, f"{x.name} still has {n} open bill{'s' if n > 1 else ''}. Finish them first.")
    db.query(DiningTable).filter(DiningTable.outlet_id == xid).update({"outlet_id": None})
    db.query(Order).filter(Order.outlet_id == xid).update({"outlet_id": None})
    log_action(db, user, "outlet.delete", f"Deleted the restaurant {x.name}", "outlet", xid)
    db.delete(x)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ tables
@router.get("/tables")
def tables(db: Session = Depends(get_db), user: Actor = Depends(need("pos", "settings"))):
    open_orders = {o.table_id: o for o in db.query(Order).options(selectinload(Order.items), selectinload(Order.kots).selectinload(Kot.lines))
                   .filter(Order.status == "open", Order.table_id.isnot(None))}
    for o in open_orders.values():
        recalc_order(db, o)
    out = []
    for t in db.query(DiningTable).filter(DiningTable.active).order_by(DiningTable.id):
        o = open_orders.get(t.id)
        out.append(row(t, order=None if not o else {
            "id": o.id, "outlet_id": o.outlet_id, "outlet_name": o.outlet_name, "total": o.total, "since": o.created_at.isoformat(),
            "items": sum(i.qty for i in o.items if not i.cancelled),
            "ready": sum(k.status == "ready" and kitchen.live(k) for k in o.kots),
            "cancel_requested": o.cancel_requested,
        }))
    return out


class TableIn(BaseModel):
    name: str
    seats: int = 4
    active: bool = True
    outlet_id: int | None = None


@router.post("/tables")
def table_add(body: TableIn, db: Session = Depends(get_db), user: Actor = Depends(need("settings"))):
    if db.query(DiningTable).filter(DiningTable.name == body.name.strip()).first():
        raise HTTPException(400, "Table name already exists")
    get_outlet(db, body.outlet_id)
    t = DiningTable(**body.model_dump() | {"name": body.name.strip()})
    db.add(t)
    db.commit()
    return row(t)


@router.put("/tables/{tid}")
def table_edit(tid: int, body: TableIn, db: Session = Depends(get_db), user: Actor = Depends(need("settings"))):
    t = db.get(DiningTable, tid)
    if not t:
        raise HTTPException(404)
    get_outlet(db, body.outlet_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(t, k, v)
    db.commit()
    return row(t)


# ------------------------------------------------------------------ orders
def get_order(db: Session, oid: int) -> Order:
    o = db.get(Order, oid)
    if not o:
        raise HTTPException(404, "Order not found")
    return o


def open_order(db: Session, oid: int) -> Order:
    """The open bill, for changing it. Locked until the change is saved, so two people never send the same dishes twice."""
    o = db.get(Order, oid, with_for_update=True)
    if not o:
        raise HTTPException(404, "Order not found")
    if o.status != "open":
        raise HTTPException(400, "This bill is already closed")
    cancel.refuse_if_waiting(o)
    return o


class OrderIn(BaseModel):
    table_id: int | None = None
    outlet_id: int | None = None  # the cafe that makes the bill; without it, the one the table belongs to
    kind: str = "dine"  # dine | takeaway
    customer: str = ""


@router.post("/orders")
def order_open(body: OrderIn, db: Session = Depends(get_db), user: Actor = Depends(need("pos"))):
    """Open a bill for a table (or return the one already open there)."""
    if body.table_id:
        existing = db.query(Order).filter(Order.table_id == body.table_id, Order.status == "open").first()
        if existing:
            return order_dict(db, existing)
        table = db.get(DiningTable, body.table_id)
        if not table:
            raise HTTPException(404, "Table not found")
    elif body.kind != "takeaway":
        raise HTTPException(400, "Pick a table or choose takeaway")
    outlet = get_outlet(db, body.outlet_id or (table.outlet_id if body.table_id else None))
    o = Order(table_id=body.table_id, kind="dine" if body.table_id else "takeaway",
              customer=body.customer, created_by=user.id, created_at=now())
    set_outlet(o, outlet)
    db.add(o)
    db.commit()
    return order_dict(db, o)


@router.get("/orders")
def orders_list(status: str = "open", db: Session = Depends(get_db), user: Actor = Depends(need("pos", "reports"))):
    q = db.query(Order)
    if status == "today":
        from ..core import day_range, today
        a, b = day_range(today())
        q = q.filter(Order.created_at >= a, Order.created_at < b)
    elif status != "all":
        q = q.filter(Order.status == status)
    return order_dicts(db, q.order_by(Order.id.desc()).limit(200))


@router.get("/orders/{oid}")
def order_get(oid: int, db: Session = Depends(get_db), user: Actor = Depends(need("pos", "reports"))):
    return order_dict(db, get_order(db, oid))


class AddItemIn(BaseModel):
    menu_item_id: int
    qty: int = Field(default=1, ge=1, le=999)
    note: str = ""


@router.post("/orders/{oid}/items")
def order_add_item(oid: int, body: AddItemIn, db: Session = Depends(get_db), user: Actor = Depends(need("pos"))):
    o = open_order(db, oid)
    mi = db.get(MenuItem, body.menu_item_id)
    if not mi or not mi.is_available:
        raise HTTPException(400, "Item not available")
    same = next((i for i in o.items if i.menu_item_id == mi.id and not i.cancelled and i.note == body.note), None)
    if same:
        same.qty += body.qty
    else:
        o.items.append(OrderItem(menu_item_id=mi.id, name=mi.name, name_ne=mi.name_ne,
                                 price=float(mi.price), qty=body.qty, note=body.note))
    recalc_order(db, o)
    db.commit()
    return order_dict(db, o)


class ItemEdit(BaseModel):
    qty: int | None = Field(default=None, ge=1, le=999)
    note: str | None = None


@router.patch("/orders/{oid}/items/{iid}")
def order_edit_item(oid: int, iid: int, body: ItemEdit, db: Session = Depends(get_db), user: Actor = Depends(need("pos"))):
    o = open_order(db, oid)
    it = next((i for i in o.items if i.id == iid and not i.cancelled), None)
    if not it:
        raise HTTPException(404)
    lines = []
    if body.qty is not None:
        lines += kitchen.take_back(db, o, it, body.qty, user)
        it.qty = body.qty
    if body.note is not None:
        it.note = body.note
        lines += kitchen.change_note(o, it)
    recalc_order(db, o)
    db.commit()
    return {**order_dict(db, o), "kitchen_slip": kitchen.slip(lines)}


@router.delete("/orders/{oid}/items/{iid}")
def order_cancel_item(oid: int, iid: int, db: Session = Depends(get_db), user: Actor = Depends(need("pos"))):
    o = open_order(db, oid)
    it = next((i for i in o.items if i.id == iid and not i.cancelled), None)
    if not it:
        raise HTTPException(404)
    lines = kitchen.take_back(db, o, it, 0, user)
    it.cancelled = True
    recalc_order(db, o)
    db.commit()
    return {**order_dict(db, o), "kitchen_slip": kitchen.slip(lines)}


@router.post("/orders/{oid}/kot")
def order_send_kot(oid: int, db: Session = Depends(get_db), user: Actor = Depends(need("pos"))):
    """Send what is new on the bill to the kitchen, as one ticket."""
    o = open_order(db, oid)
    kot = kitchen.send(db, o, user)
    db.commit()
    return {"order": order_dict(db, o), "kot_id": kot.id}


class OrderEdit(BaseModel):
    discount: float | None = Field(allow_inf_nan=False, default=None, ge=0)
    note: str | None = None
    customer: str | None = None
    customer_pan: str | None = None
    table_id: int | None = None
    outlet_id: int | None = None  # sent as null: the hotel itself


@router.patch("/orders/{oid}")
def order_edit(oid: int, body: OrderEdit, db: Session = Depends(get_db), user: Actor = Depends(need("pos"))):
    o = open_order(db, oid)
    moved_from = None
    data = body.model_dump(exclude_unset=True)
    if "discount" in data and data["discount"] > 0 and user.role not in ("owner", "manager"):
        raise HTTPException(403, "Only the manager can give a discount")
    if "table_id" in data and data["table_id"] != o.table_id:
        t = data["table_id"]
        new_table = db.get(DiningTable, t) if t is not None else None
        if not new_table:
            raise HTTPException(400, "Pick a table")
        if db.query(Order).filter(Order.table_id == t, Order.status == "open").first():
            raise HTTPException(400, "That table already has a bill")
        if o.table and any(k.status == "printed" and kitchen.live(k) for k in o.kots):
            moved_from = o.table.name  # the kitchen's paper still has the old table on it
        o.table_id, o.kind = t, "dine"
        data.pop("table_id")
        if new_table.outlet_id:
            set_outlet(o, get_outlet(db, new_table.outlet_id))  # moved to another cafe's table
    if "outlet_id" in data:
        set_outlet(o, get_outlet(db, data.pop("outlet_id")))
    for k, v in data.items():
        setattr(o, k, v)
    recalc_order(db, o)
    db.commit()
    db.refresh(o)
    return {**order_dict(db, o), "kitchen_slip": kitchen.slip([], moved_from)}


def close_order(db: Session, o: Order, status: str, user: User):
    """Completes the bill (paid, or charged to a room) and takes the dishes' ingredients out of stock, once."""
    s = get_settings(db)
    o.status, o.closed_at = status, now()
    o.fiscal_year = s["fiscal_year"]
    o.bill_no = next_bill_no(db, "R", s["fiscal_year"])
    for i in o.items:
        if not i.cancelled:
            consume_for_sale(db, i, user.id)
    kitchen.bill_closed(o)
    log_action(db, user, "order.complete", f"Bill {o.bill_no} {'charged to a room' if status == 'charged' else 'paid'} (Rs {o.total:,.0f})", "order", o.id)


class PayIn(BaseModel):
    method: str
    amount: float = Field(gt=0, le=100_000_000, allow_inf_nan=False)
    reference: str = ""


class PayOrderIn(BaseModel):
    payments: list[PayIn]
    customer: str | None = None
    customer_pan: str | None = None


@router.post("/orders/{oid}/pay")
def order_pay(oid: int, body: PayOrderIn, db: Session = Depends(get_db), user: Actor = Depends(need("pos"))):
    o = open_order(db, oid)
    recalc_order(db, o)
    if not [i for i in o.items if not i.cancelled]:
        raise HTTPException(400, "The bill is empty")
    kitchen.require_all_sent(o)
    check_payments(body.payments, o.total)
    if body.customer is not None:
        o.customer = body.customer
    if body.customer_pan is not None:
        o.customer_pan = body.customer_pan
    close_order(db, o, "paid", user)
    for p in body.payments:
        db.add(Payment(ref_type="order", ref_id=o.id, method=p.method, amount=money(p.amount),
                       reference=p.reference, created_at=o.closed_at, created_by=user.id))
    db.commit()
    return order_dict(db, o)


class RoomChargeIn(BaseModel):
    stay_id: int


@router.post("/orders/{oid}/charge-room")
def order_charge_room(oid: int, body: RoomChargeIn, db: Session = Depends(get_db), user: Actor = Depends(need("pos"))):
    """Put the bill on a guest's room account, settled at check-out."""
    o = open_order(db, oid)
    recalc_order(db, o)
    if not [i for i in o.items if not i.cancelled]:
        raise HTTPException(400, "The bill is empty")
    kitchen.require_all_sent(o)
    st = db.get(Stay, body.stay_id)
    if not st or st.status != "in":
        raise HTTPException(400, "That guest is not in-house")
    o.stay_id = st.id
    close_order(db, o, "charged", user)
    db.commit()
    return order_dict(db, o)


class VoidIn(BaseModel):
    reason: str = ""


@router.delete("/orders/{oid}")
def order_discard(oid: int, db: Session = Depends(get_db), user: Actor = Depends(need("pos"))):
    """Throw away a bill that was opened by tapping a table but never had anything added (frees the table)."""
    o = open_order(db, oid)
    if o.items:
        raise HTTPException(400, "This bill has items - cancel the bill instead")
    db.delete(o)
    db.commit()
    return {"ok": True}


@router.post("/orders/{oid}/void")
def order_void(oid: int, body: VoidIn, db: Session = Depends(get_db), user: Actor = Depends(need("pos"))):
    """Cancel an open bill. Unless it was never used, only an admin does it at once; from anyone else it becomes a request."""
    o = open_order(db, oid)
    lines = []
    if cancel.never_used(o):
        cancel.void_order(db, o, body.reason, user, restock=False)
        log_action(db, user, "order.void", f"Voided the empty bill #{o.id}", "order", o.id, {"reason": body.reason})
    else:
        _, lines = cancel.ask(db, "order", oid, body.reason, user)
    db.commit()
    return {**order_dict(db, o), "kitchen_slip": kitchen.slip(lines)}
