import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { ErrorNote, Field, Loading, RoomVisual } from "../../components/ui";
import { ApiError, api } from "../../lib/api";
import { addDays, formatDate, formatRange, formatShort, isISODate, stayProblem, todayISO } from "../../lib/dates";
import { HALF_HOURS, clock, money, plural } from "../../lib/format";
import { useTitle } from "../../lib/hooks";
import { useQuote, useRooms } from "../../lib/queries";
import { GUEST_TITLES, type Booking, type BookingInput } from "../../lib/types";
import { DateInput } from "../../components/DateInput";
import { FreeAgainNote } from "../../components/FreeAgain";

type Errors = Partial<Record<keyof BookingInput | "form", string>>;

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

function validate(f: BookingInput, capacity: number | undefined): Errors {
  const e: Errors = {};
  if (!f.room_id) e.room_id = "Choose a room.";
  const problem = stayProblem(f.check_in, f.check_out);
  if (problem) e.check_out = problem;
  if (capacity && f.guests > capacity) e.guests = `This room sleeps up to ${capacity}.`;
  if (!f.title) e.title = "Choose a title.";
  if (!f.first_name.trim()) e.first_name = "Enter your first name.";
  if (!f.last_name.trim()) e.last_name = "Enter your last name.";
  if (!EMAIL_RE.test(f.email.trim())) e.email = "Enter an email address like name@example.com.";
  const digits = f.phone.replace(/\D/g, "");
  if (digits.length < 7 || digits.length > 15) e.phone = "Enter a phone number with 7 to 15 digits.";
  if (f.special_requests.length > 1000) e.special_requests = "Keep this under 1,000 characters.";
  return e;
}

/** Half-hour arrival times a guest can pick, from early morning to late night. */
const ARRIVAL_TIMES = HALF_HOURS;

const FIELD_ORDER: (keyof BookingInput)[] = [
  "room_id", "check_in", "check_out", "guests", "title", "first_name", "last_name", "email", "phone", "special_requests",
];

export default function BookingPage() {
  useTitle("Book a room");
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const today = todayISO();
  const rooms = useRooms();
  const summaryRef = useRef<HTMLDivElement>(null);

  const initialIn = isISODate(params.get("check_in")) && params.get("check_in")! >= today ? params.get("check_in")! : addDays(today, 1);
  const initialOut =
    isISODate(params.get("check_out")) && params.get("check_out")! > initialIn ? params.get("check_out")! : addDays(initialIn, 1);

  const [form, setForm] = useState<BookingInput>({
    room_id: 0,
    check_in: initialIn,
    check_out: initialOut,
    guests: Math.max(1, Number(params.get("guests")) || 1),
    title: "",
    first_name: "",
    last_name: "",
    email: "",
    phone: "",
    special_requests: "",
    arrival_time: "",
    website: "",
  });
  const policy = useQuery({
    queryKey: ["booking-policy"],
    queryFn: () => api<{ checkin_time: string; checkout_time: string }>("/api/bookings/policy"),
    staleTime: 60 * 60 * 1000,
  });
  const [errors, setErrors] = useState<Errors>({});
  const [submitted, setSubmitted] = useState(false);

  // Pick the room from the link once the list has loaded.
  useEffect(() => {
    if (!rooms.data || form.room_id) return;
    const wanted = rooms.data.find((r) => r.slug === params.get("room"));
    const fallback = rooms.data.find((r) => r.capacity >= form.guests) ?? rooms.data[0];
    const pick = wanted ?? fallback;
    if (pick) setForm((f) => ({ ...f, room_id: pick.id, guests: Math.min(f.guests, pick.capacity) }));
  }, [rooms.data, form.room_id, form.guests, params]);

  const room = useMemo(() => rooms.data?.find((r) => r.id === form.room_id), [rooms.data, form.room_id]);
  const quote = useQuote(form.room_id || undefined, form.check_in, form.check_out, form.guests);
  const q = quote.data;
  const datesProblem = stayProblem(form.check_in, form.check_out);

  const book = useMutation({
    mutationFn: (data: BookingInput) => api<Booking>("/api/bookings", { method: "POST", body: data }),
    onSuccess: (booking) => {
      sessionStorage.setItem(`booking:${booking.reference}`, JSON.stringify(booking));
      queryClient.invalidateQueries({ queryKey: ["rooms"] });
      queryClient.invalidateQueries({ queryKey: ["quote"] });
      navigate(`/booking/${booking.reference}`, { state: { booking } });
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        setErrors({ ...(err.fieldErrors as Errors), form: err.message });
      } else {
        setErrors({ form: "We could not send your booking. Please try again." });
      }
      summaryRef.current?.focus();
    },
  });

  function set<K extends keyof BookingInput>(key: K, value: BookingInput[K]) {
    const next = { ...form, [key]: value };
    if (key === "check_in" && typeof value === "string" && value && next.check_out <= value) {
      next.check_out = addDays(value, 1);
    }
    const nextRoom = rooms.data?.find((x) => x.id === next.room_id);
    if (key === "room_id" && nextRoom && next.guests > nextRoom.capacity) next.guests = nextRoom.capacity;
    setForm(next);
    // After a first try, re-check as the guest types so fixed errors disappear.
    if (submitted) setErrors(validate(next, nextRoom?.capacity));
  }

  /** Move the stay to other dates in one go (the "free again" button). */
  function setDates(checkIn: string, checkOut: string) {
    const next = { ...form, check_in: checkIn, check_out: checkOut };
    setForm(next);
    if (submitted) setErrors(validate(next, room?.capacity));
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitted(true);
    const found = validate(form, room?.capacity);
    if (q && !q.available && !found.check_out) found.check_out = q.message ?? "This room is not free on these dates.";
    setErrors(found);
    if (Object.keys(found).length > 0) {
      window.setTimeout(() => summaryRef.current?.focus(), 0);
      return;
    }
    book.mutate({
      ...form,
      first_name: form.first_name.trim(),
      last_name: form.last_name.trim(),
      email: form.email.trim(),
      phone: form.phone.trim(),
      special_requests: form.special_requests.trim(),
    });
  }

  if (rooms.isPending) return <Loading label="Loading rooms…" />;
  if (rooms.isError) {
    return (
      <div className="container section">
        <ErrorNote message="We could not load the rooms." onRetry={() => rooms.refetch()} />
      </div>
    );
  }
  if (rooms.data.length === 0) {
    return (
      <div className="container section">
        <h1 className="h1">Book a room</h1>
        <p className="lead" style={{ marginTop: 16 }}>
          Online booking is not open yet. Please <Link to="/contact">contact us</Link> to book.
        </p>
      </div>
    );
  }

  const fieldErrors = FIELD_ORDER.filter((k) => errors[k]);
  const errorLabels: Record<string, string> = {
    room_id: "Room", check_in: "Check in", check_out: "Dates", guests: "Guests", title: "Title",
    first_name: "First name", last_name: "Last name", email: "Email", phone: "Phone", special_requests: "Special requests",
  };

  return (
    <div className="container section" style={{ paddingTop: 40 }}>
      <h1 className="h1">Book a room</h1>
      <p className="lead muted" style={{ marginTop: 12, marginBottom: 32 }}>
        Two short steps: choose your stay, then tell us who is coming.
      </p>

      <div className="two-col">
        <form className="form-card" onSubmit={onSubmit} noValidate>
          <div ref={summaryRef} tabIndex={-1} style={{ outline: "none" }}>
            {(fieldErrors.length > 0 || errors.form) && (
              <div className="notice notice-error" role="alert" style={{ marginBottom: 28 }}>
                <strong>{errors.form && fieldErrors.length === 0 ? errors.form : "Please fix the following:"}</strong>
                {fieldErrors.length > 0 && (
                  <ul>
                    {fieldErrors.map((k) => (
                      <li key={k}>
                        {errorLabels[k]}: {errors[k]}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>

          <section className="form-section" aria-labelledby="step-stay">
            <div>
              <p className="step-label">Step 1</p>
              <h2 className="h3" id="step-stay">
                Your stay
              </h2>
            </div>
            <div className="form-grid">
              <Field required label="Room" error={errors.room_id} className="span-all">
                {(p) => (
                  <select {...p} value={form.room_id || ""} onChange={(e) => set("room_id", Number(e.target.value))}>
                    {rooms.data.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name} (sleeps {r.capacity}), from {money(r.price_per_night)} a night
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              <Field required label="Check in" error={errors.check_in}>
                {(p) => <DateInput {...p} min={today} value={form.check_in} onChange={(v) => set("check_in", v)} required />}
              </Field>
              <Field required label="Check out" error={errors.check_out}>
                {(p) => (
                  <DateInput {...p} min={addDays(form.check_in || today, 1)} value={form.check_out} onChange={(v) => set("check_out", v)} required />
                )}
              </Field>
              <Field required label="Guests" error={errors.guests}>
                {(p) => (
                  <select {...p} value={form.guests} onChange={(e) => set("guests", Number(e.target.value))}>
                    {Array.from({ length: room?.capacity ?? 1 }, (_, i) => i + 1).map((n) => (
                      <option key={n} value={n}>
                        {n} {n === 1 ? "guest" : "guests"}
                      </option>
                    ))}
                  </select>
                )}
              </Field>
            </div>
            <div aria-live="polite">
              {!datesProblem && q && !q.available && (
                <div className="notice notice-warn">
                  {q.guests > (room?.capacity ?? q.guests) ? (
                    <p>{q.message}</p>
                  ) : (
                    <FreeAgainNote
                      info={q}
                      action={
                        <button type="button" className="btn btn-dark btn-sm" onClick={() => setDates(q.next_check_in!, q.next_check_out!)}>
                          Book {formatRange(q.next_check_in!, q.next_check_out!)} instead
                        </button>
                      }
                    />
                  )}
                  <p style={{ marginTop: 8 }}>
                    <Link to={`/rooms?check_in=${form.check_in}&check_out=${form.check_out}&available_only=1`}>See which other rooms are free on your dates</Link>
                  </p>
                </div>
              )}
            </div>
          </section>

          <section className="form-section" aria-labelledby="step-details">
            <div>
              <p className="step-label">Step 2</p>
              <h2 className="h3" id="step-details">
                Your details
              </h2>
            </div>
            <p className="muted" style={{ marginTop: -8 }}>
              We use these only to confirm and look after your booking. Fields marked <span className="req" style={{ color: "var(--brand-600)", fontWeight: 800 }}>*</span> are required.
            </p>
            <div className="form-grid">
              <Field required label="Title" error={errors.title}>
                {(p) => (
                  <select {...p} value={form.title} onChange={(e) => set("title", e.target.value as BookingInput["title"])} autoComplete="honorific-prefix">
                    <option value="">Choose…</option>
                    {GUEST_TITLES.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              <Field required label="First name" error={errors.first_name}>
                {(p) => <input {...p} value={form.first_name} onChange={(e) => set("first_name", e.target.value)} autoComplete="given-name" maxLength={80} />}
              </Field>
              <Field required label="Last name" error={errors.last_name}>
                {(p) => <input {...p} value={form.last_name} onChange={(e) => set("last_name", e.target.value)} autoComplete="family-name" maxLength={80} />}
              </Field>
              <Field required label="Email" error={errors.email}>
                {(p) => <input {...p} type="email" value={form.email} onChange={(e) => set("email", e.target.value)} autoComplete="email" inputMode="email" maxLength={254} />}
              </Field>
              <Field required label="Phone number" error={errors.phone}>
                {(p) => <input {...p} type="tel" value={form.phone} onChange={(e) => set("phone", e.target.value)} autoComplete="tel" inputMode="tel" maxLength={32} />}
              </Field>
              <Field label="When will you arrive?" optional error={errors.arrival_time}>
                {(p) => (
                  <select {...p} value={form.arrival_time ?? ""} onChange={(e) => set("arrival_time", e.target.value)}>
                    <option value="">Not sure yet</option>
                    {ARRIVAL_TIMES.map((t) => (
                      <option key={t} value={t}>
                        {clock(t)}
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              <Field label="Special requests" optional error={errors.special_requests} className="span-all">
                {(p) => <textarea {...p} value={form.special_requests} onChange={(e) => set("special_requests", e.target.value)} maxLength={1000} />}
              </Field>
            </div>
            <div className="honeypot" aria-hidden="true">
              <label>
                Leave this empty
                <input tabIndex={-1} autoComplete="off" value={form.website} onChange={(e) => set("website", e.target.value)} />
              </label>
            </div>
          </section>

          <div className="form-section">
            <button type="submit" className="btn btn-dark btn-submit" disabled={book.isPending}>
              {book.isPending ? "Sending your booking…" : "Book now"}
            </button>
            <p className="muted small">No payment is taken on this website. We will contact you to confirm your booking.</p>
          </div>
        </form>

        <aside className="sticky" aria-label="Your booking">
          <div className="box">
            {room && <RoomVisual images={room.images} kind={room.kind} name={room.name} thumb />}
            <h2 className="box-title">{room?.name ?? "Choose a room"}</h2>
            <dl className="kv" style={{ display: "grid", gridTemplateColumns: "max-content 1fr", gap: "8px 16px", margin: 0 }}>
              <dt className="strong">Check in</dt>
              <dd style={{ margin: 0 }}>{isISODate(form.check_in) ? formatDate(form.check_in) : "–"}</dd>
              <dt className="strong">Check out</dt>
              <dd style={{ margin: 0 }}>{isISODate(form.check_out) ? formatDate(form.check_out) : "–"}</dd>
              <dt className="strong">Guests</dt>
              <dd style={{ margin: 0 }}>{form.guests}</dd>
            </dl>
            {policy.data && (
              <p className="muted small" style={{ margin: "10px 0 0" }}>
                Check-in from {clock(policy.data.checkin_time)} · check-out by {clock(policy.data.checkout_time)}
              </p>
            )}
            <div aria-live="polite">
              {datesProblem && <p className="field-error">{datesProblem}</p>}
              {!datesProblem && quote.isPending && <p className="muted">Working out the price…</p>}
              {!datesProblem && q && (
                <>
                  {q.nightly.length <= 7 ? (
                    <ul className="price-lines">
                      {q.nightly.map((n) => (
                        <li key={n.date}>
                          <span>
                            Night of {formatShort(n.date)}
                            {n.offer && <span className="offer-tag" style={{ marginLeft: 8 }}>{n.offer}</span>}
                          </span>
                          <span className="num">{money(n.price)}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="muted">
                      {plural(q.nights, "night")}, about {money(Math.round(q.total / q.nights))} a night
                    </p>
                  )}
                  <div className="total-line" style={{ marginTop: 12 }}>
                    <span>Total</span>
                    <span className="amount">{money(q.total)}</span>
                  </div>
                  <p className={`availability ${q.available ? "ok" : "no"}`} style={{ marginTop: 8 }}>
                    {q.available ? "Free on these dates." : "Not free on these dates."}
                  </p>
                </>
              )}
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
}
