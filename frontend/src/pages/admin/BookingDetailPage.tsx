import { type UseQueryResult, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { DateInput } from "../../components/DateInput";
import { RemoveLogsDialog, isRemovable, useCanRemoveLogs } from "../../components/RemoveLogs";
import { ConfirmDialog, ErrorNote, Field, Loading, StatusBadge } from "../../components/ui";
import { api, errorMessage } from "../../lib/api";
import { addDays, formatCompactRange, formatDate, formatDateTime, formatRange, formatShort, formatShortDateTime, todayISO } from "../../lib/dates";
import { HALF_HOURS, SOURCE_LABEL, STATUS_ACTION, STATUS_LABEL, clock, money, plural } from "../../lib/format";
import { useTitle } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import type { AdminBooking, BookingDetail, BookingQuote, BookingRoomOption, BookingRooms, BookingStatus } from "../../lib/types";
import { ADMIN } from "../../config/admin";
import { useCan } from "../../lib/auth";
import { OPS } from "../../ops/paths";

const POS = "/api/admin/pos";
/** Everything on this page that one change to the booking can touch. */
const BOOKING_KEYS = ["booking", "booking-detail", "booking-rooms", "bookings", "summary", "booking-alerts"];

export default function BookingDetailPage() {
  const { id } = useParams();
  const toast = useToast();
  const canManage = useCan("bookings"); // everyone who may open Bookings may confirm and settle them
  const queryClient = useQueryClient();
  const [confirm, setConfirm] = useState<BookingStatus | null>(null);
  const [reason, setReason] = useState("");
  const [notes, setNotes] = useState("");

  const booking = useQuery({
    queryKey: ["admin", "booking", id],
    queryFn: () => api<AdminBooking>(`/api/admin/bookings/${id}`),
  });
  // The front desk's view: the stay once checked in, the hotel's times, and the history.
  const detail = useQuery({
    queryKey: ["admin", "booking-detail", id],
    queryFn: () => api<BookingDetail>(`${POS}/bookings/${id}`),
    enabled: canManage,
  });
  // The hotel's usual times, for people who may only look at the booking (the same as the website shows).
  const policy = useQuery({
    queryKey: ["booking-policy"],
    queryFn: () => api<{ checkin_time: string; checkout_time: string }>("/api/bookings/policy"),
    enabled: !canManage,
    staleTime: 10 * 60_000,
  });
  useTitle(booking.data ? `Booking ${booking.data.reference}` : "Booking");

  useEffect(() => {
    if (booking.data) setNotes(booking.data.admin_notes);
  }, [booking.data]);

  const refreshAll = () => {
    for (const key of BOOKING_KEYS) queryClient.invalidateQueries({ queryKey: ["admin", key] });
  };

  const update = useMutation({
    mutationFn: (body: { status?: BookingStatus; admin_notes?: string; reason?: string }) =>
      api<AdminBooking>(`/api/admin/bookings/${id}`, { method: "PATCH", body }),
    onSuccess: (data, body) => {
      queryClient.setQueryData(["admin", "booking", id], data);
      refreshAll();
      toast.success(body.status ? `Booking marked as ${STATUS_LABEL[body.status].toLowerCase()}.` : "Notes saved.");
      setConfirm(null);
      setReason("");
    },
    onError: (err) => {
      toast.error(errorMessage(err));
      setConfirm(null);
    },
  });

  const pay = useMutation({
    mutationFn: (paid: boolean) => api<AdminBooking>(`/api/admin/bookings/${id}/payment`, { method: "POST", body: { paid } }),
    onSuccess: (saved, paid) => {
      queryClient.setQueryData(["admin", "booking", id], saved);
      refreshAll();
      toast.success(paid ? "Marked as paid." : "Marked as unpaid.");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  if (booking.isPending) return <Loading label="Loading booking…" />;
  if (booking.isError) {
    return (
      <>
        <Link to={ADMIN + "/bookings"} className="back-link">
          ← All bookings
        </Link>
        <ErrorNote message={errorMessage(booking.error)} onRetry={() => booking.refetch()} />
      </>
    );
  }

  const b = booking.data;
  const tel = b.phone.replace(/[^+\d]/g, "");
  const source = SOURCE_LABEL[b.source] ?? b.source;
  const hotelOut = detail.data?.checkout_time ?? policy.data?.checkout_time ?? "12:00";

  function changeStatus(next: BookingStatus) {
    if (next === "cancelled" || next === "no_show") setConfirm(next);
    else update.mutate({ status: next });
  }

  return (
    <>
      <Link to={ADMIN + "/bookings"} className="back-link">
        ← All bookings
      </Link>
      <div className="page-head">
        <div>
          <h1>
            Booking <span className="num">{b.reference}</span>
          </h1>
          <p>
            Booked {formatDateTime(b.created_at)} · {b.source === "website" ? "on the website" : source}
          </p>
        </div>
        <StatusBadge status={b.status} />
      </div>

      {!canManage && (
        <p className="notice notice-info" role="note">
          This is a read-only view. Front-desk staff confirm or reject bookings, take payments and check guests in and out.
        </p>
      )}

      {canManage && (
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>Status</h2>
              <p>
                Keep a room number for the guest (under Room number), then confirm the booking, or reject it. Check-in and check-out are done on the
                Front desk screen.
              </p>
            </div>
          </div>
          {(b.status === "cancelled" || b.status === "no_show") && b.status_note && (
            <p className="notice notice-info" role="note">
              Reason: {b.status_note}
            </p>
          )}
          {b.allowed_statuses.length > 0 ? (
            <div className="row">
              {b.allowed_statuses.map((s) => (
                <button
                  key={s}
                  type="button"
                  className={`btn ${s === "cancelled" ? "btn-danger" : s === b.allowed_statuses[0] ? "btn-dark" : "btn-outline"}`}
                  onClick={() => changeStatus(s)}
                  disabled={update.isPending || (s === "confirmed" && !b.unit_number)}
                  title={s === "confirmed" && !b.unit_number ? "Choose a room number first" : undefined}
                >
                  {(b.status === "cancelled" || b.status === "no_show") && s !== "cancelled"
                    ? "Reopen booking"
                    : s === "confirmed" && b.unit_number
                      ? `Confirm booking (room ${b.unit_number})`
                      : STATUS_ACTION[s]}
                </button>
              ))}
            </div>
          ) : (
            <p className="muted">No further changes are possible here.</p>
          )}
          {b.allowed_statuses.includes("confirmed") && !b.unit_number && (
            <p className="notice notice-warn" role="note" style={{ marginTop: 12 }}>
              A booking is confirmed only with a room number. Choose a free {b.room.name} room below (“Keep for this guest”), then press Confirm booking.{" "}
              <button type="button" className="btn btn-outline btn-sm" onClick={() => document.getElementById("room-number")?.scrollIntoView({ behavior: "smooth", block: "start" })}>
                Choose a room number ↓
              </button>
            </p>
          )}
          {(b.status === "cancelled" || b.status === "no_show") && b.allowed_statuses.includes("pending") && (
            <p className="muted small" style={{ marginTop: 8 }}>
              Reopening puts the booking back to waiting: keep a room number for the guest again, then confirm it.
            </p>
          )}
          {b.status === "confirmed" && (
            <p style={{ marginTop: 12 }}>
              <Link to={OPS.rooms} className="btn btn-outline btn-sm">
                Check this guest in at the Front desk →
              </Link>
            </p>
          )}
        </section>
      )}

      {canManage && (
        <RoomPanel
          booking={b}
          detail={detail.data}
          confirming={update.isPending}
          onConfirm={b.allowed_statuses.includes("confirmed") ? () => update.mutate({ status: "confirmed" }) : undefined}
        />
      )}
      {canManage && <TimingPanel booking={b} detail={detail.data} onSaved={refreshAll} />}

      <section className="panel" style={{ marginTop: 24 }}>
        <div className="panel-head">
          <div>
            <h2>Payment</h2>
            <p>
              The guest pays at the hotel reception.
              {b.payment_status === "paid" && b.paid_at ? ` Paid ${formatDateTime(b.paid_at)}.` : ""}
            </p>
          </div>
          <span className={`badge ${b.payment_status === "paid" ? "status-confirmed" : "status-pending"}`}>
            {b.payment_status === "paid" ? `Paid ${money(b.total_amount)}` : `Unpaid ${money(b.total_amount)}`}
          </span>
        </div>
        {canManage && (
          <div className="row">
            {b.payment_status === "unpaid" ? (
              <button type="button" className="btn btn-dark" disabled={pay.isPending} onClick={() => pay.mutate(true)}>
                Mark as paid at reception
              </button>
            ) : (
              <button type="button" className="btn btn-outline" disabled={pay.isPending} onClick={() => pay.mutate(false)}>
                Mark as unpaid
              </button>
            )}
          </div>
        )}
      </section>

      <div className="grid-3" style={{ marginTop: 24 }}>
        <section className="panel" style={{ margin: 0 }}>
          <div className="panel-head">
            <h2>Guest</h2>
          </div>
          <dl className="kv">
            <dt>Name</dt>
            <dd>
              {b.title} {b.first_name} {b.last_name}
            </dd>
            <dt>Email</dt>
            <dd>{b.email ? <a href={`mailto:${b.email}?subject=Your booking ${b.reference}`}>{b.email}</a> : <span className="muted">Not given</span>}</dd>
            <dt>Phone</dt>
            <dd>
              <a href={`tel:${tel}`}>{b.phone}</a>
            </dd>
            <dt>Booked by</dt>
            <dd>{source}</dd>
            <dt>Requests</dt>
            <dd style={{ whiteSpace: "pre-line" }}>{b.special_requests || <span className="muted">None</span>}</dd>
          </dl>
        </section>

        <section className="panel" style={{ margin: 0 }}>
          <div className="panel-head">
            <h2>Stay</h2>
          </div>
          <dl className="kv">
            <dt>Room type</dt>
            <dd>
              <Link to={`${ADMIN}/rooms/${b.room.id}`}>{b.room.name}</Link>
            </dd>
            <dt>Room number</dt>
            <dd>{b.unit_number ? <strong>{b.unit_number}</strong> : <span className="muted">Not given yet</span>}</dd>
            <dt>Check in</dt>
            <dd>{formatDate(b.check_in)}</dd>
            <dt>Arrives around</dt>
            <dd>{b.arrival_time ? clock(b.arrival_time) : <span className="muted">Not said</span>}</dd>
            <dt>Check out</dt>
            <dd>{formatDate(b.check_out)}</dd>
            <dt>Leaves by</dt>
            <dd>
              {b.departure_time ? (
                <>
                  <strong>{clock(b.departure_time)}</strong> <span className="muted">(agreed)</span>
                </>
              ) : (
                <span className="muted">{clock(hotelOut)} (usual time)</span>
              )}
            </dd>
            <dt>Length</dt>
            <dd>{plural(b.nights, "night")}</dd>
            <dt>Guests</dt>
            <dd>{b.guests}</dd>
          </dl>
        </section>

        <section className="panel" style={{ margin: 0 }}>
          <div className="panel-head">
            <h2>Price</h2>
          </div>
          <ul className="price-lines" style={{ listStyle: "none", padding: 0, margin: 0 }}>
            {b.price_breakdown.map((n) => (
              <li key={n.date} style={{ display: "flex", justifyContent: "space-between", padding: "6px 0", borderBottom: "1px solid var(--line-soft)" }}>
                <span>Night of {formatShort(n.date)}</span>
                <span className="num">{money(n.price)}</span>
              </li>
            ))}
          </ul>
          <div className="row" style={{ justifyContent: "space-between", marginTop: 12, fontWeight: 700, fontSize: 20 }}>
            <span>Total</span>
            <span className="num">{money(b.total_amount)}</span>
          </div>
        </section>
      </div>

      <section className="panel" style={{ marginTop: 24 }}>
        {!canManage ? (
          <>
            <h2 style={{ marginBottom: 6 }}>Notes from staff</h2>
            <p style={{ whiteSpace: "pre-line" }}>{b.admin_notes || <span className="muted">No notes.</span>}</p>
          </>
        ) : (
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              update.mutate({ admin_notes: notes });
            }}
          >
            <Field label="Notes" hint="Only the hotel team sees these. For example: called the guest, arriving late.">
              {(p) => <textarea {...p} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={4000} />}
            </Field>
            <div>
              <button type="submit" className="btn btn-dark" disabled={update.isPending || notes === b.admin_notes}>
                Save notes
              </button>
            </div>
          </form>
        )}
      </section>

      {canManage && <HistoryPanel detail={detail} />}

      <ConfirmDialog
        open={confirm === "cancelled" || confirm === "no_show"}
        title={confirm === "no_show" ? `Mark ${b.reference} as a no-show?` : `Cancel booking ${b.reference}?`}
        confirmLabel={confirm === "no_show" ? "Yes, the guest did not come" : "Yes, cancel it"}
        danger
        busy={update.isPending}
        onConfirm={() => confirm && update.mutate({ status: confirm, reason })}
        onCancel={() => {
          setConfirm(null);
          setReason("");
        }}
      >
        <p>
          {confirm === "no_show"
            ? `The room is given back for other guests from tonight. The booking stays on record as a no-show.`
            : `The room becomes free for other guests on these dates. Let ${b.first_name} know by phone or email.`}
          {b.unit_number ? ` Room ${b.unit_number} is no longer kept for this guest.` : ""}
        </p>
        <label className="field-label" htmlFor="status-reason" style={{ display: "block", marginTop: 12, fontWeight: 600 }}>
          Reason (optional)
        </label>
        <input
          id="status-reason"
          value={reason}
          maxLength={200}
          onChange={(e) => setReason(e.target.value)}
          placeholder={confirm === "no_show" ? "e.g. did not answer the phone" : "e.g. guest changed plans"}
          style={{ width: "100%" }}
        />
      </ConfirmDialog>
    </>
  );
}

/**
 * The numbered room. Before the guest arrives: every room of the booked type on any floor, who is in each one now,
 * who has it kept for later dates, and which can be kept for this guest. Once the guest is in: their room and stay.
 */
function RoomPanel({ booking, detail, onConfirm, confirming = false }: {
  booking: AdminBooking;
  detail?: BookingDetail;
  /** Given while the booking waits: confirm it, once a room number is kept. */
  onConfirm?: () => void;
  confirming?: boolean;
}) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const upcoming = booking.status === "pending" || booking.status === "confirmed";
  const rooms = useQuery({
    queryKey: ["admin", "booking-rooms", booking.id],
    queryFn: () => api<BookingRooms>(`${POS}/bookings/${booking.id}/rooms`),
    enabled: upcoming,
  });
  const assign = useMutation({
    mutationFn: (unit_id: number | null) => api(`${POS}/bookings/${booking.id}/room`, { method: "POST", body: { unit_id } }),
    onSuccess: (_data, unit_id) => {
      for (const key of BOOKING_KEYS) queryClient.invalidateQueries({ queryKey: ["admin", key] });
      toast.success(unit_id === null ? "The room is no longer kept for this guest." : "Room reserved for this guest.");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const stay = detail?.stay;
  if (!upcoming) {
    if (!stay) return null;
    const inHouse = stay.status === "in";
    return (
      <section className="panel" style={{ marginTop: 24 }}>
        <div className="panel-head">
          <div>
            <h2>{inHouse ? "In the house now" : "The stay"}</h2>
            <p>
              {inHouse
                ? "The guest is staying in this room. A room change, a longer stay, payments and check-out are done on the Front desk screen."
                : stay.status === "out"
                  ? "The guest has checked out."
                  : "The check-in was cancelled."}
            </p>
          </div>
          {inHouse && stay.overdue && <span className="badge status-cancelled">Past leaving time</span>}
        </div>
        <dl className="stay-now">
          <div>
            <dt>Room</dt>
            <dd>
              <strong className="num">{stay.room_number}</strong> <span className="muted">floor {stay.floor}</span>
            </dd>
          </div>
          <div>
            <dt>Checked in</dt>
            <dd>{formatShortDateTime(stay.checkin_at)}</dd>
          </div>
          <div>
            <dt>{inHouse ? "Leaves" : "Checked out"}</dt>
            <dd>{formatShortDateTime(inHouse || !stay.checkout_at ? stay.expected_checkout : stay.checkout_at)}</dd>
          </div>
          <div>
            <dt>Guests</dt>
            <dd>{stay.guests}</dd>
          </div>
          <div>
            <dt>{inHouse ? "Bill so far" : `Bill ${stay.bill_no ?? ""}`}</dt>
            <dd className="num">{money(stay.total)}</dd>
          </div>
          {inHouse && (
            <div>
              <dt>Still to pay</dt>
              <dd className="num">
                <strong>{money(stay.due)}</strong>
              </dd>
            </div>
          )}
        </dl>
        {inHouse && (
          <p style={{ marginTop: 12 }}>
            <Link to={OPS.rooms} className="btn btn-outline btn-sm">
              Open the Front desk →
            </Link>
          </p>
        )}
      </section>
    );
  }

  const list = rooms.data?.rooms ?? [];
  const floors = [...new Set(list.map((r) => r.floor))].sort((x, y) => x - y);
  const freeCount = list.filter((r) => r.free).length;

  return (
    <section className="panel" style={{ marginTop: 24, scrollMarginTop: 80 }} id="room-number">
      <div className="panel-head">
        <div>
          <h2>Room number</h2>
          <p>
            Every {booking.room.name} room, on every floor, for {formatRange(booking.check_in, booking.check_out)} ({plural(booking.nights, "night")}). Keep a
            free one for this guest: nobody else is then given it on these nights. You can change it any time before check-in.
          </p>
        </div>
        {booking.unit_number && <span className="badge status-confirmed">Room {booking.unit_number}</span>}
      </div>
      {rooms.isPending && <Loading label="Loading rooms…" />}
      {rooms.isError && <ErrorNote message={errorMessage(rooms.error)} onRetry={() => rooms.refetch()} />}
      {rooms.data && list.length === 0 && (
        <p className="notice notice-info" role="note">
          The {booking.room.name} type has no numbered rooms yet. Add them in Settings → Rooms &amp; tables.
        </p>
      )}
      {rooms.data && list.length > 0 && freeCount === 0 && !booking.unit_number && (
        <p className="notice notice-info" role="note">
          No single {booking.room.name} room is free for all these nights. Move another guest's reserved room, or check again later.
        </p>
      )}
      {floors.map((fl) => (
        <div key={fl} className="unit-floor">
          <h3>Floor {fl}</h3>
          <ul className="unit-rows">
            {list
              .filter((r) => r.floor === fl)
              .map((r) => (
                <UnitRow key={r.id} r={r} busy={assign.isPending} canAssign={!!rooms.data?.can_assign} onKeep={() => assign.mutate(r.id)} />
              ))}
          </ul>
        </div>
      ))}
      {booking.unit_number && onConfirm && (
        <div className="notice notice-info" role="status" style={{ marginTop: 12 }}>
          Room <strong>{booking.unit_number}</strong> is kept for {booking.first_name}.{" "}
          <button type="button" className="btn btn-dark btn-sm" disabled={confirming} onClick={onConfirm}>
            Confirm booking (room {booking.unit_number})
          </button>
        </div>
      )}
      {booking.unit_number && booking.status === "pending" && (
        <button type="button" className="btn btn-outline btn-sm" style={{ marginTop: 12 }} disabled={assign.isPending} onClick={() => assign.mutate(null)}>
          Stop keeping room {booking.unit_number}
        </button>
      )}
      {booking.unit_number && booking.status === "confirmed" && (
        <p className="muted small" style={{ marginTop: 12 }}>
          A confirmed booking keeps its room number. To change it, keep another free room above. To free the room, move the booking back to waiting first.
        </p>
      )}
    </section>
  );
}

/** One numbered room: free or not for this booking, who is in it now, and who has it kept for later dates. */
function UnitRow({ r, busy, canAssign, onKeep }: { r: BookingRoomOption; busy: boolean; canAssign: boolean; onKeep: () => void }) {
  const state = r.assigned ? "is-chosen" : r.free ? "is-free" : "is-taken";
  const label = r.assigned ? "Kept for this guest" : r.free ? (r.maintenance_now ? "Free · under repair now" : "Free for these nights") : "Not free";
  return (
    <li className={`unit-row ${state}`}>
      <div className="unit-id">
        <span className="unit-no num">{r.number}</span>
        <span className={`unit-tag ${state}`}>{label}</span>
      </div>
      <div className="unit-info">
        {r.now ? (
          <p>
            <span className="unit-label">In the room now</span> <strong>{r.now.guest_name}</strong> · {plural(r.now.guests, "guest")} · since{" "}
            {formatShortDateTime(r.now.checkin_at)} · leaves {formatShortDateTime(r.now.expected_checkout)}
            {r.now.booking_reference && <> · booking {r.now.booking_reference}</>}
            {r.now.overdue && <span className="badge status-cancelled" style={{ marginLeft: 6 }}>Past leaving time</span>}
            {r.now.leaves_before && !r.assigned && <span className="muted"> · leaves before this guest arrives</span>}
          </p>
        ) : (
          <p className="muted">
            <span className="unit-label">In the room now</span> Nobody{r.status === "cleaning" ? " · being cleaned" : ""}
            {r.maintenance_now ? " · under repair" : ""}
          </p>
        )}
        {r.reserved.length > 0 && (
          <ul className="unit-kept" aria-label={`Room ${r.number} is kept for`}>
            {r.reserved.map((x) => (
              <li key={x.id} className={x.clash ? "clash" : ""}>
                <span className="unit-label">{x.clash ? "Same nights" : "Kept for"}</span>
                <Link to={`${ADMIN}/bookings/${x.id}`}>{x.reference}</Link> {x.guest_name} · {formatCompactRange(x.check_in, x.check_out)}
                {x.arrival_time && <> · arrives {clock(x.arrival_time)}</>}
                {x.status === "pending" && <span className="muted"> · waiting for approval</span>}
              </li>
            ))}
            {r.reserved_count > r.reserved.length && <li className="muted">and {plural(r.reserved_count - r.reserved.length, "more booking")}</li>}
          </ul>
        )}
        {!r.free && !r.assigned && !r.reserved.some((x) => x.clash) && <p className="unit-why">{r.reason}</p>}
        {r.notes && <p className="muted">Note: {r.notes}</p>}
      </div>
      <div className="unit-act">
        {r.assigned ? (
          <span className="badge status-confirmed">✓ Kept</span>
        ) : (
          <button type="button" className="btn btn-dark btn-sm" disabled={!r.free || busy || !canAssign} onClick={onKeep} title={r.free ? undefined : r.reason}>
            Keep for this guest
          </button>
        )}
      </div>
    </li>
  );
}

/**
 * When the guest comes and goes: the dates, the time they will arrive, and the time they leave on the last day (a late
 * check-out agreed with them; empty means the hotel's usual check-out time). Once the guest is in, only the leaving
 * time changes here; a longer stay is added on the Front desk.
 */
function TimingPanel({ booking, detail, onSaved }: { booking: AdminBooking; detail?: BookingDetail; onSaved: () => void }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const upcoming = booking.status === "pending" || booking.status === "confirmed";
  const inHouse = booking.status === "checked_in";
  const initial = { check_in: booking.check_in, check_out: booking.check_out, arrival_time: booking.arrival_time ?? "", departure_time: booking.departure_time };
  const [form, setForm] = useState(initial);
  const key = JSON.stringify(initial);
  useEffect(() => setForm(JSON.parse(key)), [key]); // saved here or elsewhere: show what is stored now

  const datesChanged = form.check_in !== booking.check_in || form.check_out !== booking.check_out;
  const datesOk = !!form.check_in && !!form.check_out && form.check_out > form.check_in;
  const quote = useQuery({
    queryKey: ["admin", "booking-quote", booking.id, form.check_in, form.check_out],
    queryFn: () =>
      api<BookingQuote>(`${POS}/reservations/quote`, {
        query: { room_type_id: booking.room.id, check_in: form.check_in, check_out: form.check_out, skip_booking_id: booking.id },
      }),
    enabled: upcoming && datesChanged && datesOk,
  });

  const save = useMutation({
    mutationFn: () => {
      const body: Record<string, string> = { departure_time: form.departure_time };
      if (upcoming) {
        body.arrival_time = form.arrival_time;
        if (datesChanged) Object.assign(body, { check_in: form.check_in, check_out: form.check_out });
      }
      return api(`${POS}/bookings/${booking.id}`, { method: "PATCH", body });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin", "booking"] });
      onSaved();
      toast.success("Saved.");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  if (!upcoming && !inHouse) return null;
  const hotelIn = detail?.checkin_time ?? "14:00";
  const hotelOut = detail?.checkout_time ?? "12:00";
  const changed = JSON.stringify(form) !== key;
  const blocked = upcoming && datesChanged && (!datesOk || !!quote.data?.problem);
  const times = (current: string) => (current && !HALF_HOURS.includes(current) ? [current, ...HALF_HOURS].sort() : HALF_HOURS);
  const set = (field: keyof typeof form, value: string) => setForm((f) => ({ ...f, [field]: value }));

  return (
    <section className="panel" style={{ marginTop: 24 }}>
      <div className="panel-head">
        <div>
          <h2>Arrival and departure</h2>
          <p>
            The hotel's usual times: check-in from {clock(hotelIn)}, check-out by {clock(hotelOut)} (Front desk → Settings).{" "}
            {inHouse
              ? "The guest is in the house: agree a late check-out on their last day here. A longer stay is added on the Front desk."
              : "Change the dates or times the guest asked for. A leaving time later than usual is a late check-out: the room is kept for them until then."}
          </p>
        </div>
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <div className="timing-grid">
          {upcoming && (
            <Field label="Check-in date">
              {(p) => <DateInput {...p} value={form.check_in} min={booking.check_in < todayISO() ? booking.check_in : todayISO()} onChange={(v) => set("check_in", v)} />}
            </Field>
          )}
          {upcoming && (
            <Field label="Arrives around" hint={`Check-in is from ${clock(hotelIn)}. An earlier time is an early check-in.`}>
              {(p) => (
                <select {...p} value={form.arrival_time} onChange={(e) => set("arrival_time", e.target.value)}>
                  <option value="">Not said</option>
                  {times(form.arrival_time).map((t) => (
                    <option key={t} value={t}>
                      {clock(t)}
                      {t < hotelIn ? " (early check-in)" : ""}
                    </option>
                  ))}
                </select>
              )}
            </Field>
          )}
          {upcoming && (
            <Field label="Check-out date">
              {(p) => <DateInput {...p} value={form.check_out} min={addDays(form.check_in || todayISO(), 1)} onChange={(v) => set("check_out", v)} />}
            </Field>
          )}
          <Field label="Leaves by" hint={`On ${formatShort(inHouse ? (detail?.stay?.expected_checkout.slice(0, 10) ?? booking.check_out) : form.check_out)}.`}>
            {(p) => (
              <select {...p} value={form.departure_time} onChange={(e) => set("departure_time", e.target.value)}>
                <option value="">Usual time ({clock(hotelOut)})</option>
                {times(form.departure_time).map((t) => (
                  <option key={t} value={t}>
                    {clock(t)}
                    {t > hotelOut ? " (late check-out)" : t < hotelOut ? " (early)" : ""}
                  </option>
                ))}
              </select>
            )}
          </Field>
        </div>

        {upcoming && datesChanged && datesOk && (
          <div className="notice notice-info" role="status" style={{ marginTop: 14 }}>
            {quote.isPending && "Checking the new dates…"}
            {quote.data?.problem && <strong>{quote.data.problem}</strong>}
            {quote.data && !quote.data.problem && (
              <>
                {formatRange(form.check_in, form.check_out)} ({plural(quote.data.nights.length, "night")}): a {booking.room.name} room is free every night.
                The price is worked out when you save: nights already booked keep their price, new nights take today's prices (now{" "}
                {money(booking.total_amount)}).
                {booking.unit_number ? ` Room ${booking.unit_number} stays kept for the guest if nobody else has it on the new nights.` : ""}
              </>
            )}
          </div>
        )}
        {upcoming && datesChanged && !datesOk && (
          <p className="field-error" style={{ marginTop: 10 }}>
            The check-out date must be after the check-in date.
          </p>
        )}

        <div className="row" style={{ marginTop: 14 }}>
          <button type="submit" className="btn btn-dark" disabled={!changed || blocked || save.isPending}>
            {save.isPending ? "Saving…" : "Save"}
          </button>
          {changed && (
            <button type="button" className="btn btn-outline" onClick={() => setForm(JSON.parse(key))} disabled={save.isPending}>
              Undo changes
            </button>
          )}
        </div>
      </form>
    </section>
  );
}

/** Everything done to the booking, oldest first. */
function HistoryPanel({ detail }: { detail: UseQueryResult<BookingDetail> }) {
  const canRemove = useCanRemoveLogs();
  const [removing, setRemoving] = useState<number[] | null>(null);
  const removable = canRemove ? (detail.data?.history ?? []).filter((h) => isRemovable(h.action)).map((h) => h.id) : [];
  return (
    <section className="panel" style={{ marginTop: 24 }}>
      <div className="panel-head">
        <div>
          <h2>History</h2>
          <p>Who did what with this booking, and when.</p>
        </div>
        {removable.length > 0 && (
          <button type="button" className="btn btn-outline btn-sm" onClick={() => setRemoving(removable)}>
            Remove booking logs
          </button>
        )}
      </div>
      {detail.isPending && <Loading label="Loading history…" />}
      {detail.isError && <ErrorNote message={errorMessage(detail.error)} onRetry={() => detail.refetch()} />}
      {detail.data && (
        <ol className="history">
          {detail.data.history.map((h) => (
            <li key={h.id}>
              <time>{formatDateTime(h.at)}</time>
              <span>
                <strong>{h.who}</strong> · {h.summary}
                {removable.includes(h.id) && (
                  <button type="button" className="link-remove" aria-label={`Remove: ${h.summary}`} onClick={() => setRemoving([h.id])}>
                    Remove
                  </button>
                )}
              </span>
            </li>
          ))}
          {detail.data.history.length === 0 && <li className="muted">Nothing recorded yet.</li>}
        </ol>
      )}
      <RemoveLogsDialog ids={removing} onClose={() => setRemoving(null)} />
    </section>
  );
}
