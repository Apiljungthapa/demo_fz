import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { ConfirmDialog, ErrorNote, Field, Loading } from "../../components/ui";
import { site } from "../../config/site";
import { ApiError, api, errorMessage } from "../../lib/api";
import { formatMedium, nightsBetween } from "../../lib/dates";
import { money } from "../../lib/format";
import { useTitle } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import type { AdminRoom, Page, SeasonalRate, SeasonalRateInput } from "../../lib/types";
import { DateInput } from "../../components/DateInput";
import { ADMIN } from "../../config/admin";

export default function PricesPage() {
  useTitle("Prices");
  const rooms = useQuery({
    queryKey: ["admin", "rooms", "all"],
    queryFn: () => api<Page<AdminRoom>>("/api/admin/rooms", { query: { page_size: 100 } }),
  });

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Prices</h1>
          <p>Set the normal price for each room, and special prices for busy or quiet dates.</p>
        </div>
      </div>
      {rooms.isPending && <Loading label="Loading rooms…" />}
      {rooms.isError && <ErrorNote message={errorMessage(rooms.error)} onRetry={() => rooms.refetch()} />}
      {rooms.data && rooms.data.items.length === 0 && (
        <div className="empty">
          <p className="h4">No rooms yet</p>
          <p className="muted" style={{ margin: "8px 0 16px" }}>
            Add a room first, then set its prices here.
          </p>
          <Link to={ADMIN + "/rooms/new"} className="btn btn-dark">
            Add a room
          </Link>
        </div>
      )}
      {rooms.data && rooms.data.items.length > 0 && (
        <>
          <BasePrices rooms={rooms.data.items} />
          <SeasonalPrices rooms={rooms.data.items} />
        </>
      )}
    </>
  );
}

function BasePrices({ rooms }: { rooms: AdminRoom[] }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [values, setValues] = useState<Record<number, string>>({});

  useEffect(() => {
    setValues(Object.fromEntries(rooms.map((r) => [r.id, String(r.price_per_night)])));
  }, [rooms]);

  const changed = rooms.filter((r) => values[r.id] !== undefined && Number(values[r.id]) !== r.price_per_night);
  const invalid = changed.filter((r) => !values[r.id] || Number.isNaN(Number(values[r.id])) || Number(values[r.id]) <= 0);

  const save = useMutation({
    mutationFn: () =>
      api<void>("/api/admin/prices", {
        method: "PUT",
        body: { prices: changed.map((r) => ({ room_id: r.id, price_per_night: Number(values[r.id]) })) },
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin", "rooms"] });
      queryClient.invalidateQueries({ queryKey: ["rooms"] });
      toast.success(changed.length === 1 ? "Price saved." : `${changed.length} prices saved.`);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  return (
    <section className="panel panel-flush">
      <div className="panel-head">
        <div>
          <h2>Normal price a night</h2>
          <p>Used on every night that has no seasonal price.</p>
        </div>
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (changed.length && !invalid.length) save.mutate();
        }}
      >
        <div className="table-wrap">
          <table className="table table-stack">
            <thead>
              <tr>
                <th scope="col">Room</th>
                <th scope="col" className="right">
                  Current price
                </th>
                <th scope="col" className="right">
                  New price
                </th>
              </tr>
            </thead>
            <tbody>
              {rooms.map((r) => {
                const bad = invalid.includes(r);
                return (
                  <tr key={r.id}>
                    <td data-label="Room">
                      <span className="strong">{r.name}</span>
                      {!r.is_active && <span className="muted small"> (hidden)</span>}
                    </td>
                    <td data-label="Current price" className="right num">
                      {money(r.price_per_night)}
                    </td>
                    <td data-label="New price">
                      <div className="input-prefix" style={{ maxWidth: 220, marginLeft: "auto", marginRight: 0 }}>
                        <span>{site.currencyLabel}</span>
                        <input
                          type="number"
                          min={1}
                          step="1"
                          inputMode="decimal"
                          aria-label={`New price for ${r.name}`}
                          aria-invalid={bad || undefined}
                          value={values[r.id] ?? ""}
                          onChange={(e) => setValues((v) => ({ ...v, [r.id]: e.target.value }))}
                          style={{ height: 44 }}
                        />
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="row" style={{ justifyContent: "flex-end", padding: "16px 24px 20px" }}>
          {invalid.length > 0 && <span className="field-error">Prices must be more than 0.</span>}
          {changed.length > 0 && !invalid.length && <span className="muted">{changed.length} unsaved {changed.length === 1 ? "change" : "changes"}</span>}
          <button type="button" className="btn btn-outline" disabled={!changed.length} onClick={() => setValues(Object.fromEntries(rooms.map((r) => [r.id, String(r.price_per_night)])))}>
            Undo
          </button>
          <button type="submit" className="btn btn-dark" disabled={!changed.length || invalid.length > 0 || save.isPending}>
            {save.isPending ? "Saving…" : "Save prices"}
          </button>
        </div>
      </form>
    </section>
  );
}

const blankRate = (roomId: number): Record<keyof SeasonalRateInput, string> => ({
  room_id: String(roomId),
  name: "",
  start_date: "",
  end_date: "",
  price_per_night: "",
});

function SeasonalPrices({ rooms }: { rooms: AdminRoom[] }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [showPast, setShowPast] = useState(false);
  const [editing, setEditing] = useState<SeasonalRate | null>(null);
  const [form, setForm] = useState(blankRate(rooms[0].id));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [toDelete, setToDelete] = useState<SeasonalRate | null>(null);

  const rates = useQuery({
    queryKey: ["admin", "rates", showPast],
    queryFn: () => api<SeasonalRate[]>("/api/admin/rates", { query: { include_past: showPast } }),
  });

  const roomPrice = useMemo(() => Object.fromEntries(rooms.map((r) => [r.id, r.price_per_night])), [rooms]);

  function reset() {
    setEditing(null);
    setForm(blankRate(rooms[0].id));
    setErrors({});
  }

  const save = useMutation({
    mutationFn: (body: SeasonalRateInput) =>
      editing
        ? api<SeasonalRate>(`/api/admin/rates/${editing.id}`, { method: "PUT", body })
        : api<SeasonalRate>("/api/admin/rates", { method: "POST", body }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin", "rates"] });
      queryClient.invalidateQueries({ queryKey: ["quote"] });
      queryClient.invalidateQueries({ queryKey: ["rooms"] });
      toast.success(editing ? "Seasonal price updated." : "Seasonal price added.");
      reset();
    },
    onError: (err) => {
      if (err instanceof ApiError) setErrors({ ...err.fieldErrors, form: err.message });
      toast.error(errorMessage(err));
    },
  });

  const remove = useMutation({
    mutationFn: (rate: SeasonalRate) => api<void>(`/api/admin/rates/${rate.id}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin", "rates"] });
      queryClient.invalidateQueries({ queryKey: ["quote"] });
      toast.success("Seasonal price deleted.");
      setToDelete(null);
      if (editing && toDelete && editing.id === toDelete.id) reset();
    },
    onError: (err) => {
      toast.error(errorMessage(err));
      setToDelete(null);
    },
  });

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    const found: Record<string, string> = {};
    if (form.name.trim().length < 2) found.name = "Give it a name, for example Festival week.";
    if (!form.start_date) found.start_date = "Choose the first night.";
    if (!form.end_date) found.end_date = "Choose the last night.";
    if (form.start_date && form.end_date && form.end_date < form.start_date) found.end_date = "The last night must be on or after the first.";
    const price = Number(form.price_per_night);
    if (!form.price_per_night || Number.isNaN(price) || price <= 0) found.price_per_night = "Enter the price for one night.";
    setErrors(found);
    if (Object.keys(found).length) return;
    save.mutate({
      room_id: Number(form.room_id),
      name: form.name.trim(),
      start_date: form.start_date,
      end_date: form.end_date,
      price_per_night: price,
    });
  }

  const set = (key: keyof SeasonalRateInput, value: string) => setForm((f) => ({ ...f, [key]: value }));

  return (
    <section className="panel" style={{ marginTop: 24 }}>
      <div className="panel-head">
        <div>
          <h2>Seasonal prices</h2>
          <p>A different price on certain nights, for example during a festival. The dates include both the first and the last night.</p>
        </div>
      </div>

      <form onSubmit={onSubmit} noValidate className="stack" style={{ background: "var(--soft-2)", padding: 20, border: "1px solid var(--line)" }}>
        <h3 className="h4">{editing ? `Edit “${editing.name}”` : "Add a seasonal price"}</h3>
        {errors.form && !Object.keys(errors).some((k) => k !== "form") && (
          <p className="notice notice-error" role="alert">
            {errors.form}
          </p>
        )}
        <div className="form-grid">
          <Field required label="Room" error={errors.room_id}>
            {(p) => (
              <select {...p} value={form.room_id} onChange={(e) => set("room_id", e.target.value)}>
                {rooms.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field required label="Name" error={errors.name}>
            {(p) => <input {...p} value={form.name} onChange={(e) => set("name", e.target.value)} maxLength={80} placeholder="Festival week" />}
          </Field>
          <Field required label="First night" error={errors.start_date}>
            {(p) => <DateInput {...p} value={form.start_date} onChange={(v) => set("start_date", v)} />}
          </Field>
          <Field required label="Last night" error={errors.end_date}>
            {(p) => <DateInput {...p} min={form.start_date || undefined} value={form.end_date} onChange={(v) => set("end_date", v)} />}
          </Field>
          <Field
            required
            label="Price a night"
            error={errors.price_per_night}
            hint={`Normal price: ${money(roomPrice[Number(form.room_id)] ?? 0)}`}
          >
            {(p) => (
              <div className="input-prefix">
                <span>{site.currencyLabel}</span>
                <input {...p} type="number" min={1} step="1" value={form.price_per_night} onChange={(e) => set("price_per_night", e.target.value)} />
              </div>
            )}
          </Field>
        </div>
        <div className="row">
          <button type="submit" className="btn btn-dark" disabled={save.isPending}>
            {save.isPending ? "Saving…" : editing ? "Save changes" : "Add seasonal price"}
          </button>
          {editing && (
            <button type="button" className="btn btn-outline" onClick={reset}>
              Cancel
            </button>
          )}
        </div>
      </form>

      <div className="row" style={{ justifyContent: "space-between", margin: "24px 0 8px" }}>
        <h3 className="h4">{showPast ? "All seasonal prices" : "Current and upcoming"}</h3>
        <label className="check">
          <input type="checkbox" checked={showPast} onChange={(e) => setShowPast(e.target.checked)} />
          Show past ones too
        </label>
      </div>

      {rates.isPending && <Loading />}
      {rates.isError && <ErrorNote message={errorMessage(rates.error)} onRetry={() => rates.refetch()} />}
      {rates.data && rates.data.length === 0 && <p className="muted">No seasonal prices. Every night uses the normal price.</p>}
      {rates.data && rates.data.length > 0 && (
        <div className="table-wrap">
          <table className="table table-stack">
            <thead>
              <tr>
                <th scope="col">Room</th>
                <th scope="col">Name</th>
                <th scope="col">Nights</th>
                <th scope="col" className="right">
                  Price a night
                </th>
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rates.data.map((r) => (
                <tr key={r.id}>
                  <td data-label="Room" className="strong">
                    {r.room_name}
                  </td>
                  <td data-label="Name">{r.name}</td>
                  <td data-label="Nights">
                    {formatMedium(r.start_date)} – {formatMedium(r.end_date)}
                    <div className="muted small">{nightsBetween(r.start_date, r.end_date) + 1} nights</div>
                  </td>
                  <td data-label="Price a night" className="right num strong">
                    {money(r.price_per_night)}
                    <div className="muted small" style={{ fontWeight: 400 }}>
                      normal {money(roomPrice[r.room_id] ?? 0)}
                    </div>
                  </td>
                  <td data-label="">
                    <div className="actions">
                      <button
                        type="button"
                        className="btn btn-outline btn-sm"
                        onClick={() => {
                          setEditing(r);
                          setErrors({});
                          setForm({
                            room_id: String(r.room_id),
                            name: r.name,
                            start_date: r.start_date,
                            end_date: r.end_date,
                            price_per_night: String(r.price_per_night),
                          });
                          window.scrollTo({ top: 0 });
                        }}
                      >
                        Edit
                      </button>
                      <button type="button" className="btn btn-danger btn-sm" onClick={() => setToDelete(r)}>
                        Delete
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <ConfirmDialog
        open={!!toDelete}
        title={`Delete “${toDelete?.name ?? ""}”?`}
        confirmLabel="Delete"
        danger
        busy={remove.isPending}
        onConfirm={() => toDelete && remove.mutate(toDelete)}
        onCancel={() => setToDelete(null)}
      >
        Those nights go back to the normal price. Bookings already made keep the price they were booked at.
      </ConfirmDialog>
    </section>
  );
}
