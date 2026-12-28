import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type KeyboardEvent } from "react";
import { Field } from "../../components/ui";
import { api, errorMessage } from "../../lib/api";
import { money } from "../../lib/format";
import { useToast } from "../../lib/toast";
import type { DishStock, DishStockSection, StockItem, StockMeta } from "../../lib/types";

/**
 * What a dish takes from stock when it is sold. Two common cases, one list:
 *  - sold as it is (a bottle of Coke, a can of beer): one stock item, 1 per sale;
 *  - made in the kitchen (a plate of momo): each ingredient and how much one plate uses (chicken 0.15 kg, flour 0.1 kg…).
 * Completing a bill (paid, or charged to a room) takes these out of stock once.
 */

const POS = "/api/admin/pos";

export interface StockUse {
  track: boolean;
  lines: { inv_item_id: number | ""; qty: string }[];
}

/** Every dish's stock use, cost and portions left, by dish id. */
export function useDishStock() {
  const q = useQuery({
    queryKey: ["admin", "dish-stock"],
    queryFn: () => api<DishStockSection[]>(`${POS}/menu`),
  });
  const byId = new Map<number, DishStock>();
  for (const s of q.data ?? []) for (const d of s.items) byId.set(d.id, d);
  return { byId, query: q };
}

export function stockUseOf(dish?: DishStock): StockUse {
  const lines = (dish?.recipe ?? []).map((r) => ({ inv_item_id: r.inv_item_id, qty: String(r.qty) }));
  return { track: lines.length > 0, lines };
}

/** Why the stock part cannot be saved as it is, or null. */
export function stockUseProblem(v: StockUse): string | null {
  if (!v.track) return null;
  if (v.lines.length === 0) return "Add the stock item this takes, or untick “Take from stock when sold”.";
  if (v.lines.some((l) => !l.inv_item_id)) return "Choose a stock item on every line (or remove the empty line).";
  if (v.lines.some((l) => !(Number(l.qty) > 0))) return "Enter how much one portion takes, more than 0, on every line.";
  return null;
}

export function sameStockUse(a: StockUse, b: StockUse): boolean {
  const norm = (v: StockUse) => (v.track ? v.lines.map((l) => `${l.inv_item_id}:${Number(l.qty)}`).join("|") : "");
  return norm(a) === norm(b);
}

/** Save the stock use of a dish (an empty list stops taking stock). */
export function saveStockUse(dishId: number, v: StockUse) {
  const recipe = v.track ? v.lines.map((l) => ({ inv_item_id: Number(l.inv_item_id), qty: Number(l.qty) })) : [];
  return api(`${POS}/menu/items/${dishId}/recipe`, { method: "PUT", body: { recipe } });
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const qtyText = (n: number) => (Number.isInteger(n) ? String(n) : String(Number(n.toFixed(3))));

/** "= 150 g" under a quantity in kg, "= 30 ml" under one in litres. */
function smallUnit(qty: number, unit: string): string | null {
  const u = unit.trim().toLowerCase();
  if (!(qty > 0) || qty >= 1) return null;
  if (["kg", "kgs", "kilo", "kilogram", "kilograms"].includes(u)) return `= ${qtyText(qty * 1000)} g`;
  if (["l", "ltr", "litre", "liter", "litres", "liters"].includes(u)) return `= ${qtyText(qty * 1000)} ml`;
  return null;
}

/** The short line under a dish in the menu list. */
export function StockNote({ dish }: { dish?: DishStock }) {
  if (!dish) return null;
  if (!dish.recipe.length) return <div className="stock-note muted small">Stock: not taken from stock</div>;
  const what =
    dish.recipe.length === 1
      ? `${dish.recipe[0].name} × ${qtyText(dish.recipe[0].qty)} ${dish.recipe[0].unit}`
      : `${dish.recipe.length} ingredients`;
  const left = dish.portions_left ?? 0;
  return (
    <div className={`stock-note small ${left === 0 ? "is-out" : left <= 5 ? "is-low" : ""}`}>
      Stock: {what} · {left === 0 ? "none left" : `${plural(left, "portion")} left`}
      {dish.cost_known && dish.price > 0 && <> · costs {money(dish.stock_cost)}</>}
    </div>
  );
}

/** The "Take from stock" part of the dish form. */
export function StockUseEditor({ value, onChange, dishName, price, error }: {
  value: StockUse;
  onChange: (v: StockUse) => void;
  dishName: string;
  price: number;
  error?: string;
}) {
  const items = useQuery({
    queryKey: ["admin", "stock-items"],
    queryFn: () => api<StockItem[]>(`${POS}/inventory`, { query: { include_inactive: true } }),
    staleTime: 30_000,
  });
  const [adding, setAdding] = useState(false);
  const all = items.data ?? [];
  const byId = new Map(all.map((i) => [i.id, i]));
  const lines = value.lines;
  const setLine = (n: number, patch: Partial<StockUse["lines"][number]>) =>
    onChange({ ...value, lines: lines.map((l, i) => (i === n ? { ...l, ...patch } : l)) });

  const chosen = lines.map((l) => (l.inv_item_id ? byId.get(Number(l.inv_item_id)) : undefined));
  const complete = lines.length > 0 && lines.every((l, i) => chosen[i] && Number(l.qty) > 0);
  const cost = lines.reduce((sum, l, i) => sum + (chosen[i] ? Number(l.qty) * chosen[i]!.cost : 0), 0);
  const noCost = chosen.filter((c) => c && !(c.cost > 0)).map((c) => c!.name);
  const left = complete ? Math.min(...lines.map((l, i) => Math.max(0, Math.floor(chosen[i]!.stock / Number(l.qty) + 1e-9)))) : null;

  return (
    <fieldset className="stock-use">
      <legend className="strong">Stock</legend>
      <label className="check">
        <input
          type="checkbox"
          checked={value.track}
          onChange={(e) => onChange({ track: e.target.checked, lines: e.target.checked && !lines.length ? [{ inv_item_id: "", qty: "1" }] : lines })}
        />
        Take from stock when sold
      </label>
      <p className="muted small">
        Each portion sold is taken out of stock when its bill is completed (paid, or charged to a room). A cancelled bill takes nothing.
      </p>

      {value.track && (
        <>
          <p className="small">
            <strong>Sold as it is</strong> (a Coke bottle, a can of beer): choose that stock item, 1 per sale. <strong>Made in the kitchen</strong>{" "}
            (momo, curry): add each ingredient and how much one plate uses, for example chicken 0.15 kg.
          </p>
          {items.isError && <p className="field-error">Could not load the stock items: {errorMessage(items.error)}</p>}
          <ul className="stock-lines">
            {lines.map((l, n) => {
              const it = chosen[n];
              const q = Number(l.qty);
              const hint = it ? smallUnit(q, it.unit) : null;
              return (
                <li key={n} className="stock-line">
                  <select
                    aria-label={`Stock item ${n + 1}`}
                    value={l.inv_item_id}
                    onChange={(e) => setLine(n, { inv_item_id: e.target.value ? Number(e.target.value) : "" })}
                  >
                    <option value="">{items.isPending ? "Loading…" : "Choose a stock item"}</option>
                    {all
                      .filter((x) => (x.active || x.id === l.inv_item_id) && (x.id === l.inv_item_id || !lines.some((o) => o.inv_item_id === x.id)))
                      .map((x) => (
                        <option key={x.id} value={x.id}>
                          {x.name} ({x.unit}) · {qtyText(x.stock)} in stock{x.active ? "" : " · switched off"}
                        </option>
                      ))}
                  </select>
                  <div className="stock-qty">
                    <input
                      type="number"
                      inputMode="decimal"
                      min={0}
                      step="any"
                      aria-label={`How much one portion takes${it ? `, in ${it.unit}` : ""}`}
                      value={l.qty}
                      onChange={(e) => setLine(n, { qty: e.target.value })}
                    />
                    <span className="unit">{it?.unit ?? ""}</span>
                  </div>
                  <span className="stock-line-cost small muted num">
                    {hint && <span>{hint}</span>}
                    {it && it.cost > 0 && q > 0 && <span>{money(q * it.cost)}</span>}
                  </span>
                  <button type="button" className="btn btn-outline btn-sm" aria-label="Remove this line" onClick={() => onChange({ ...value, lines: lines.filter((_, i) => i !== n) })}>
                    Remove
                  </button>
                </li>
              );
            })}
          </ul>
          <div className="row">
            <button type="button" className="btn btn-outline btn-sm" onClick={() => onChange({ ...value, lines: [...lines, { inv_item_id: "", qty: "" }] })}>
              + Add an ingredient
            </button>
            {!adding && (
              <button type="button" className="btn btn-outline btn-sm" onClick={() => setAdding(true)}>
                + New stock item
              </button>
            )}
          </div>
          {adding && (
            <NewStockItem
              defaultName={dishName}
              onCancel={() => setAdding(false)}
              onCreated={(it) => {
                setAdding(false);
                const empty = lines.findIndex((l) => !l.inv_item_id);
                const line = { inv_item_id: it.id, qty: empty >= 0 && lines[empty].qty ? lines[empty].qty : "1" };
                onChange({ track: true, lines: empty >= 0 ? lines.map((l, i) => (i === empty ? line : l)) : [...lines, line] });
              }}
            />
          )}

          {complete && (
            <dl className="stock-sum">
              <div>
                <dt>Stock cost of one portion</dt>
                <dd className="num">{money(cost)}{noCost.length > 0 && <span className="muted small"> (no cost price for {noCost.join(", ")})</span>}</dd>
              </div>
              {price > 0 && cost > 0 && (
                <div>
                  <dt>Left after stock cost</dt>
                  <dd className="num">
                    {money(price - cost)} <span className="muted">({Math.round(((price - cost) / price) * 100)}% of the price)</span>
                  </dd>
                </div>
              )}
              <div>
                <dt>Stock is enough for</dt>
                <dd className={left === 0 ? "warn-text" : ""}>{left === 0 ? "none: stock is used up" : plural(left ?? 0, "portion")}</dd>
              </div>
            </dl>
          )}
        </>
      )}
      {error && <p className="field-error">{error}</p>}
    </fieldset>
  );
}

/** Add a stock item without leaving the dish: usually the drink itself (Coke 500 ml, 24 bottles in the store). */
function NewStockItem({ defaultName, onCancel, onCreated }: { defaultName: string; onCancel: () => void; onCreated: (it: StockItem) => void }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const meta = useQuery({ queryKey: ["admin", "stock-meta"], queryFn: () => api<StockMeta>(`${POS}/stock-meta`), staleTime: 60_000 });
  const cats = meta.data?.categories.map((c) => c.name) ?? [];
  const units = meta.data?.units.map((u) => u.name) ?? [];
  const pick = (list: string[], wanted: string[]) => wanted.find((w) => list.includes(w)) ?? list[0] ?? "";
  const [f, setF] = useState({ name: defaultName.trim(), category: "", unit: "", cost: "", opening_stock: "", reorder_level: "" });
  const category = f.category || pick(cats, ["Drinks", "Beverages", "Food"]);
  const unit = f.unit || pick(units, ["btl", "bottle", "pcs"]);
  const create = useMutation({
    mutationFn: () =>
      api<StockItem>(`${POS}/inventory`, {
        method: "POST",
        body: {
          name: f.name.trim(), category, unit, cost: Number(f.cost) || 0,
          opening_stock: Number(f.opening_stock) || 0, reorder_level: Number(f.reorder_level) || 0,
        },
      }),
    onSuccess: (it) => {
      queryClient.invalidateQueries({ queryKey: ["admin", "stock-items"] });
      toast.success(`Stock item “${it.name}” added.`);
      onCreated(it);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));
  const ok = f.name.trim() && category && unit && Number(f.cost || 0) >= 0 && Number(f.opening_stock || 0) >= 0;
  // This box sits inside the dish form: Enter here adds the stock item instead of saving the dish half-done.
  const onEnter = (e: KeyboardEvent) => {
    if (e.key !== "Enter" || (e.target as HTMLElement).tagName === "BUTTON") return;
    e.preventDefault();
    if (ok && !create.isPending) create.mutate();
  };
  return (
    <div className="new-stock" onKeyDown={onEnter}>
      <p className="strong">New stock item</p>
      <div className="new-stock-grid">
        <Field required label="Name">{(p) => <input {...p} value={f.name} maxLength={100} onChange={(e) => set("name", e.target.value)} />}</Field>
        <Field required label="Category">
          {(p) => (
            <select {...p} value={category} onChange={(e) => set("category", e.target.value)}>
              {cats.map((c) => <option key={c}>{c}</option>)}
            </select>
          )}
        </Field>
        <Field required label="Counted in">
          {(p) => (
            <select {...p} value={unit} onChange={(e) => set("unit", e.target.value)}>
              {units.map((u) => <option key={u}>{u}</option>)}
            </select>
          )}
        </Field>
        <Field label="Cost price per unit" optional>
          {(p) => <input {...p} type="number" inputMode="decimal" min={0} step="any" value={f.cost} onChange={(e) => set("cost", e.target.value)} />}
        </Field>
        <Field label="In the store now" optional>
          {(p) => <input {...p} type="number" inputMode="decimal" min={0} step="any" value={f.opening_stock} onChange={(e) => set("opening_stock", e.target.value)} />}
        </Field>
        <Field label="Warn when down to" optional>
          {(p) => <input {...p} type="number" inputMode="decimal" min={0} step="any" value={f.reorder_level} onChange={(e) => set("reorder_level", e.target.value)} />}
        </Field>
      </div>
      {meta.isError && <p className="field-error">{errorMessage(meta.error)}</p>}
      <p className="muted small">Later purchases are added under Stock on the front desk (Stock in), so the count stays right.</p>
      <div className="row">
        <button type="button" className="btn btn-dark btn-sm" disabled={!ok || create.isPending} onClick={() => create.mutate()}>
          {create.isPending ? "Adding…" : "Add stock item"}
        </button>
        <button type="button" className="btn btn-outline btn-sm" onClick={onCancel} disabled={create.isPending}>
          Cancel
        </button>
      </div>
    </div>
  );
}
