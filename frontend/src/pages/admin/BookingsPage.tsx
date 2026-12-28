import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { ErrorNote, Field, Loading, Pagination, StatusBadge } from "../../components/ui";
import { api, downloadFile, errorMessage } from "../../lib/api";
import { formatDateTime, formatRange } from "../../lib/dates";
import { STATUS_LABEL, count, money } from "../../lib/format";
import { useDebounced, useTitle } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import type { AdminRoom, BookingPage, BookingStatus, Page } from "../../lib/types";
import { DateInput } from "../../components/DateInput";
import { ADMIN } from "../../config/admin";
import { useCan } from "../../lib/auth";

const STATUSES: BookingStatus[] = ["pending", "confirmed", "checked_in", "checked_out", "cancelled", "no_show"];

const SORTS = [
  { value: "created_at:desc", label: "Newest bookings first" },
  { value: "created_at:asc", label: "Oldest bookings first" },
  { value: "check_in:asc", label: "Check-in: soonest first" },
  { value: "check_in:desc", label: "Check-in: latest first" },
  { value: "total_amount:desc", label: "Total: highest first" },
  { value: "total_amount:asc", label: "Total: lowest first" },
  { value: "guest:asc", label: "Guest name: A to Z" },
];

export default function BookingsPage() {
  useTitle("Bookings");
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const toast = useToast();
  const canManage = useCan("bookings"); // everyone who may open Bookings may confirm and settle them
  const queryClient = useQueryClient();
  // Confirming is done on the booking itself, once a room number is kept for the guest; only rejecting is done here.
  const reject = useMutation({
    mutationFn: (id: number) => api(`/api/admin/bookings/${id}`, { method: "PATCH", body: { status: "cancelled" } }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin"] });
      toast.success("Booking rejected.");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const status = (params.get("status") ?? "") as BookingStatus | "";
  const roomId = params.get("room_id") ?? "";
  const dateField = params.get("date_field") ?? "check_in";
  const dateFrom = params.get("date_from") ?? "";
  const dateTo = params.get("date_to") ?? "";
  const sortValue = `${params.get("sort") ?? "created_at"}:${params.get("order") ?? "desc"}`;
  const page = Math.max(1, Number(params.get("page")) || 1);
  const pageSize = Number(params.get("page_size")) || 20;

  const [search, setSearch] = useState(params.get("q") ?? "");
  const q = useDebounced(search.trim(), 350);

  function update(changes: Record<string, string | null>, keepPage = false) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    if (!keepPage) next.delete("page");
    setParams(next, { replace: true });
  }

  useEffect(() => {
    if ((params.get("q") ?? "") !== q) update({ q: q || null });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);

  const [sort, order] = sortValue.split(":");
  const filters = {
    q: params.get("q") ?? undefined,
    room_id: roomId || undefined,
    date_field: dateField,
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
  };

  const rooms = useQuery({
    queryKey: ["admin", "rooms", "all"],
    queryFn: () => api<Page<AdminRoom>>("/api/admin/rooms", { query: { page_size: 100 } }),
    staleTime: 60_000,
  });

  const bookings = useQuery({
    queryKey: ["admin", "bookings", filters, status, sort, order, page, pageSize],
    queryFn: () =>
      api<BookingPage>("/api/admin/bookings", {
        query: { ...filters, status: status || undefined, sort, order, page, page_size: pageSize },
      }),
    placeholderData: keepPreviousData,
  });

  const counts = bookings.data?.status_counts;
  const allCount = counts ? Object.values(counts).reduce((a, b) => a + b, 0) : undefined;
  const filtersOn = !!(params.get("q") || roomId || dateFrom || dateTo);
  const [exporting, setExporting] = useState(false);

  async function exportCsv() {
    setExporting(true);
    try {
      await downloadFile("/api/admin/bookings/export.csv", { ...filters, status: status || undefined }, "bookings.csv");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setExporting(false);
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Bookings</h1>
          <p>
            {canManage
              ? "Open a new booking to keep a room number for the guest and confirm it, or reject it. Look up any guest."
              : "Every booking made on the website, who booked and when. Front-desk staff confirm them."}
          </p>
        </div>
        <button type="button" className="btn btn-outline" onClick={exportCsv} disabled={exporting}>
          {exporting ? "Preparing file…" : "Download as spreadsheet (CSV)"}
        </button>
      </div>

      <div className="status-tabs" role="group" aria-label="Show bookings by status">
        <button type="button" aria-pressed={!status} onClick={() => update({ status: null })}>
          All {allCount !== undefined && <span className="n">{count(allCount)}</span>}
        </button>
        {STATUSES.map((s) => (
          <button key={s} type="button" aria-pressed={status === s} onClick={() => update({ status: s })}>
            {STATUS_LABEL[s]} {counts && <span className="n">{count(counts[s])}</span>}
          </button>
        ))}
      </div>

      <div className="panel" style={{ marginBottom: 16 }}>
        <div className="toolbar" style={{ marginBottom: 0 }}>
          <Field label="Search" className="grow">
            {(p) => (
              <input
                {...p}
                type="search"
                placeholder="Name, email, phone or reference"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            )}
          </Field>
          <Field label="Room">
            {(p) => (
              <select {...p} value={roomId} onChange={(e) => update({ room_id: e.target.value })}>
                <option value="">All rooms</option>
                {rooms.data?.items.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Dates are">
            {(p) => (
              <select {...p} value={dateField} onChange={(e) => update({ date_field: e.target.value === "check_in" ? null : e.target.value })}>
                <option value="check_in">Check-in date</option>
                <option value="stay">Staying on</option>
                <option value="created_at">Date booked</option>
              </select>
            )}
          </Field>
          <Field label="From">
            {(p) => <DateInput {...p} value={dateFrom} onChange={(v) => update({ date_from: v })} />}
          </Field>
          <Field label="To">
            {(p) => <DateInput {...p} value={dateTo} min={dateFrom || undefined} onChange={(v) => update({ date_to: v })} />}
          </Field>
          <Field label="Sort by">
            {(p) => (
              <select
                {...p}
                value={sortValue}
                onChange={(e) => {
                  const [s, o] = e.target.value.split(":");
                  update({ sort: s === "created_at" ? null : s, order: o === "desc" && s === "created_at" ? null : o });
                }}
              >
                {SORTS.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            )}
          </Field>
        </div>
        {filtersOn && (
          <div style={{ marginTop: 12 }}>
            <button
              type="button"
              className="btn btn-plain btn-sm"
              onClick={() => {
                setSearch("");
                setParams(status ? { status } : {}, { replace: true });
              }}
            >
              Clear search and filters
            </button>
          </div>
        )}
      </div>

      <section className="panel panel-flush" aria-live="polite">
        {bookings.isPending && <Loading label="Loading bookings…" />}
        {bookings.isError && (
          <div style={{ padding: 24 }}>
            <ErrorNote message={errorMessage(bookings.error)} onRetry={() => bookings.refetch()} />
          </div>
        )}
        {bookings.data && bookings.data.items.length === 0 && (
          <div style={{ padding: 24 }}>
            <div className="empty">
              <p className="h4">No bookings found</p>
              <p className="muted" style={{ marginTop: 8 }}>
                {filtersOn || status ? "Try a different search or clear the filters." : "New bookings from the website will appear here."}
              </p>
            </div>
          </div>
        )}
        {bookings.data && bookings.data.items.length > 0 && (
          <div className="table-wrap" style={{ opacity: bookings.isFetching ? 0.6 : 1 }}>
            <table className="table table-stack">
              <thead>
                <tr>
                  <th scope="col">Reference</th>
                  <th scope="col">Guest</th>
                  <th scope="col">Room</th>
                  <th scope="col">Stay</th>
                  {!canManage && (
                    <th scope="col" className="right">
                      Guests
                    </th>
                  )}
                  <th scope="col" className="right">
                    Total
                  </th>
                  <th scope="col">Status</th>
                  <th scope="col">Payment</th>
                  {!canManage && <th scope="col">Booked</th>}
                  {canManage && <th scope="col">Action</th>}
                </tr>
              </thead>
              <tbody>
                {bookings.data.items.map((b) => (
                  <tr key={b.id} className="clickable" onClick={() => navigate(`${ADMIN}/bookings/${b.id}`)}>
                    <td data-label="Reference">
                      <Link to={`${ADMIN}/bookings/${b.id}`} className="strong num" onClick={(e) => e.stopPropagation()}>
                        {b.reference}
                      </Link>
                    </td>
                    <td data-label="Guest">
                      <div className="strong">
                        {b.title} {b.first_name} {b.last_name}
                      </div>
                      <div className="muted small nowrap">{b.phone}</div>
                    </td>
                    <td data-label="Room">
                      <div>{b.room.name}</div>
                      {(b.status === "pending" || b.status === "confirmed" || b.status === "checked_in") && (
                        <div className="muted small">{b.unit_number ? `Room ${b.unit_number}` : "No room number yet"}</div>
                      )}
                    </td>
                    <td data-label="Stay">
                      <div className="nowrap">{formatRange(b.check_in, b.check_out)}</div>
                      <div className="muted small">
                        {b.nights} {b.nights === 1 ? "night" : "nights"}
                      </div>
                    </td>
                    {!canManage && (
                      <td data-label="Guests" className="right num">
                        {b.guests}
                      </td>
                    )}
                    <td data-label="Total" className="right num strong">
                      {money(b.total_amount)}
                    </td>
                    <td data-label="Status">
                      <StatusBadge status={b.status} />
                    </td>
                    <td data-label="Payment">
                      <span className={`badge ${b.payment_status === "paid" ? "status-confirmed" : "status-pending"}`}>
                        {b.payment_status === "paid" ? "Paid" : "Unpaid"}
                      </span>
                      <div className="muted small">At reception</div>
                    </td>
                    {!canManage && (
                      <td data-label="Booked" className="small">
                        {formatDateTime(b.created_at)}
                      </td>
                    )}
                    {canManage && (
                      <td data-label="Action" onClick={(e) => e.stopPropagation()}>
                        {b.status === "pending" ? (
                          <div className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
                            <Link to={`${ADMIN}/bookings/${b.id}`} className="btn btn-dark btn-sm" title="Keep a room number for the guest, then confirm the booking">
                              Choose room
                            </Link>
                            <button
                              type="button"
                              className="btn btn-outline btn-sm"
                              disabled={reject.isPending}
                              onClick={() => window.confirm(`Reject the booking from ${b.first_name} ${b.last_name}?`) && reject.mutate(b.id)}
                            >
                              Reject
                            </button>
                          </div>
                        ) : (
                          <span className="muted small">—</span>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {bookings.data && (
          <div style={{ padding: "0 24px 20px" }}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <Pagination
                page={bookings.data.page}
                pages={bookings.data.pages}
                total={bookings.data.total}
                pageSize={bookings.data.page_size}
                onPage={(n) => update({ page: String(n) }, true)}
              />
              {bookings.data.total > 0 && (
                <label className="row small" style={{ gap: 8, marginTop: 16 }}>
                  Rows per page
                  <select value={pageSize} onChange={(e) => update({ page_size: e.target.value === "20" ? null : e.target.value })} style={{ width: 90, height: 40 }}>
                    {[20, 50, 100].map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </div>
          </div>
        )}
      </section>
    </>
  );
}
