import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { Field, StatusBadge } from "../../components/ui";
import { site } from "../../config/site";
import { errorMessage } from "../../lib/api";
import { formatDate, formatDateTime } from "../../lib/dates";
import { money, plural } from "../../lib/format";
import { useTitle } from "../../lib/hooks";
import { useBookingLookup } from "../../lib/queries";
import type { Booking } from "../../lib/types";

function storedBooking(reference: string | undefined, state: unknown): Booking | null {
  const fromState = (state as { booking?: Booking } | null)?.booking;
  if (fromState && fromState.reference === reference) return fromState;
  if (!reference) return null;
  try {
    const raw = sessionStorage.getItem(`booking:${reference}`);
    return raw ? (JSON.parse(raw) as Booking) : null;
  } catch {
    return null;
  }
}

/** Payment is always at the hotel reception: this just tells the guest the amount to bring. */
function PaymentBox({ booking }: { booking: Booking }) {
  if (booking.status === "cancelled") return null;
  if (booking.payment_status === "paid") {
    return (
      <div className="notice notice-ok" role="status" style={{ marginBottom: 32 }}>
        <strong>Payment received: {money(booking.total_amount)}.</strong> Paid at the hotel. Thank you.
      </div>
    );
  }
  return (
    <section className="box pay-box" style={{ marginBottom: 32 }}>
      <h2 className="box-title">Payment at reception</h2>
      <p className="muted">
        Total to pay when you arrive: <strong>{money(booking.total_amount)}</strong>. You can pay in cash or by wallet at the hotel reception. Nothing is paid on this website.
      </p>
    </section>
  );
}

export default function BookingConfirmedPage() {
  const { reference } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const stored = storedBooking(reference, location.state);
  const justBooked = !!(location.state as { booking?: Booking } | null)?.booking;

  const [refInput, setRefInput] = useState(reference ?? "");
  const [emailInput, setEmailInput] = useState("");
  const [search, setSearch] = useState<{ reference: string; email: string } | null>(null);
  const lookup = useBookingLookup(search?.reference, search?.email, !!search && !stored);

  const booking = stored ?? lookup.data ?? null;
  useTitle(booking ? `Booking ${booking.reference}` : "Find your booking");

  function onLookup(e: FormEvent) {
    e.preventDefault();
    const ref = refInput.trim().toUpperCase();
    const email = emailInput.trim();
    if (!ref || !email) return;
    if (ref !== reference) navigate(`/booking/${ref}`, { replace: true });
    setSearch({ reference: ref, email });
  }

  if (!booking) {
    return (
      <div className="container section" style={{ maxWidth: 640 }}>
        <h1 className="h1">Find your booking</h1>
        <p className="lead muted" style={{ marginTop: 12, marginBottom: 28 }}>
          Enter the booking reference and the email address you booked with.
        </p>
        <form className="stack form-card" onSubmit={onLookup}>
          <Field required label="Booking reference" hint="It starts with FP, for example FP7K3P9Q.">
            {(p) => <input {...p} value={refInput} onChange={(e) => setRefInput(e.target.value)} autoCapitalize="characters" required />}
          </Field>
          <Field required label="Email">
            {(p) => <input {...p} type="email" value={emailInput} onChange={(e) => setEmailInput(e.target.value)} autoComplete="email" required />}
          </Field>
          {lookup.isError && (
            <p className="notice notice-error" role="alert">
              {errorMessage(lookup.error)}
            </p>
          )}
          <div>
            <button type="submit" className="btn btn-dark" disabled={lookup.isFetching}>
              {lookup.isFetching ? "Looking…" : "Find booking"}
            </button>
          </div>
        </form>
      </div>
    );
  }

  return (
    <div className="container section" style={{ maxWidth: 860, paddingTop: 40 }}>
      {justBooked ? (
        <div className="notice notice-ok" role="status" style={{ marginBottom: 32 }}>
          <strong>Thank you, {booking.first_name}. We have your booking.</strong> We will contact you soon to confirm it.
        </div>
      ) : null}

      <h1 className="h2" style={{ marginBottom: 24 }}>
        {justBooked ? "Booking received" : "Your booking"}
      </h1>
      <p className="step-label">Booking reference</p>
      <p className="reference">{booking.reference}</p>
      <div className="row" style={{ marginTop: 12, marginBottom: 32 }}>
        <StatusBadge status={booking.status} />
        {booking.status === "pending" && <span className="muted">Waiting for the hotel to confirm</span>}
      </div>
      <PaymentBox booking={booking} />
      <p className="muted" style={{ marginBottom: 32 }}>
        Keep this reference. You need it, with your email, to look up the booking or when you call us.
      </p>

      <div className="grid-2" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 340px), 1fr))", gap: 24 }}>
        <section className="box">
          <h2 className="box-title">Your stay</h2>
          <dl className="facts">
            <div>
              <dt>Room</dt>
              <dd>
                <Link to={`/rooms/${booking.room.slug}`}>{booking.room.name}</Link>
              </dd>
            </div>
            <div>
              <dt>Check in</dt>
              <dd>{formatDate(booking.check_in)}</dd>
            </div>
            <div>
              <dt>Check out</dt>
              <dd>{formatDate(booking.check_out)}</dd>
            </div>
            <div>
              <dt>Length</dt>
              <dd>
                {plural(booking.nights, "night")}, {plural(booking.guests, "guest")}
              </dd>
            </div>
          </dl>
          <div className="total-line">
            <span>Total</span>
            <span className="amount">{money(booking.total_amount)}</span>
          </div>
        </section>

        <section className="box">
          <h2 className="box-title">Your details</h2>
          <dl className="facts">
            <div>
              <dt>Name</dt>
              <dd>
                {booking.title} {booking.first_name} {booking.last_name}
              </dd>
            </div>
            <div>
              <dt>Email</dt>
              <dd style={{ overflowWrap: "anywhere" }}>{booking.email}</dd>
            </div>
            <div>
              <dt>Phone</dt>
              <dd>{booking.phone}</dd>
            </div>
            {booking.special_requests && (
              <div>
                <dt>Requests</dt>
                <dd style={{ whiteSpace: "pre-line" }}>{booking.special_requests}</dd>
              </div>
            )}
            <div>
              <dt>Booked on</dt>
              <dd>{formatDateTime(booking.created_at)}</dd>
            </div>
          </dl>
        </section>
      </div>

      <section style={{ marginTop: 40 }}>
        <h2 className="h3">What happens next</h2>
        <ol style={{ lineHeight: 1.8, paddingLeft: 22, marginTop: 12 }}>
          <li>We check the booking and contact you by phone or email to confirm it.</li>
          <li>Pay at the hotel reception when you arrive.</li>
          <li>
            To change or cancel, call us on {site.phone} or email {site.email} with your reference.
          </li>
        </ol>
      </section>

      <div className="row no-print" style={{ marginTop: 32 }}>
        <button type="button" className="btn btn-outline" onClick={() => window.print()}>
          Print this page
        </button>
        <Link to="/" className="btn btn-dark">
          Back to the home page
        </Link>
      </div>
    </div>
  );
}
