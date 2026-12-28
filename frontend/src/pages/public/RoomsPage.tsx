import { Link, useSearchParams } from "react-router";
import { NightlyPrice, OfferList } from "../../components/OfferList";
import { ErrorNote, Field, Loading, RoomVisual } from "../../components/ui";
import { site } from "../../config/site";
import { addDays, formatRange, isISODate, stayProblem, todayISO } from "../../lib/dates";
import { money, plural } from "../../lib/format";
import { useTitle } from "../../lib/hooks";
import { useRooms } from "../../lib/queries";
import { DateInput } from "../../components/DateInput";
import { FreeAgainNote } from "../../components/FreeAgain";

const SORTS = [
  { value: "recommended", label: "Recommended" },
  { value: "price_asc", label: "Price: low to high" },
  { value: "price_desc", label: "Price: high to low" },
  { value: "capacity_desc", label: "Most guests first" },
];

const PRICE_LIMITS = [2000, 3000, 4000, 5000, 7500, 10000];

/** The same booking link, moved to the dates the room is free again. */
function laterParams(params: URLSearchParams, checkIn: string, checkOut: string): URLSearchParams {
  const next = new URLSearchParams(params);
  next.set("check_in", checkIn);
  next.set("check_out", checkOut);
  return next;
}

export default function RoomsPage() {
  useTitle("Rooms");
  const [params, setParams] = useSearchParams();
  const today = todayISO();

  const checkIn = params.get("check_in") ?? "";
  const checkOut = params.get("check_out") ?? "";
  const guests = params.get("guests") ?? "";
  const maxPrice = params.get("max_price") ?? "";
  const sort = params.get("sort") ?? "recommended";
  const availableOnly = params.get("available_only") === "1";

  const hasDates = isISODate(checkIn) && isISODate(checkOut);
  const dateProblem = checkIn || checkOut ? stayProblem(checkIn, checkOut) : null;

  const rooms = useRooms({
    check_in: checkIn,
    check_out: checkOut,
    guests: guests ? Number(guests) : undefined,
    max_price: maxPrice ? Number(maxPrice) : undefined,
    sort,
    available_only: availableOnly,
  });

  function update(changes: Record<string, string | null>) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    setParams(next, { replace: true });
  }

  const filtersOn = !!(checkIn || checkOut || guests || maxPrice || availableOnly || sort !== "recommended");
  const list = rooms.data ?? [];
  const datesApplied = hasDates && !dateProblem;

  return (
    <>
      <section className="dark">
        <div className="container page-hero">
          <h1 className="h1">Rooms</h1>
          <p className="lead">Every room is clean and quiet, with its own bathroom. Choose your dates to see prices for your stay.</p>
        </div>
      </section>

      <section className="container section-tight" style={{ paddingBottom: "var(--section)" }}>
        <form className="filters" aria-label="Filter rooms" onSubmit={(e) => e.preventDefault()}>
          <div className="grid">
            <Field required label="Check in">
              {(p) => (
                <DateInput
                  {...p}
                  min={today}
                  value={checkIn}
                  onChange={(v) => {
                    const value = v;
                    update({ check_in: value, check_out: value && (!checkOut || checkOut <= value) ? addDays(value, 1) : checkOut });
                  }}
                />
              )}
            </Field>
            <Field required label="Check out">
              {(p) => (
                <DateInput
                  {...p}
                  min={addDays(checkIn || today, 1)}
                  value={checkOut}
                  onChange={(v) => update({ check_out: v })}
                />
              )}
            </Field>
            <Field required label="Guests">
              {(p) => (
                <select {...p} value={guests} onChange={(e) => update({ guests: e.target.value })}>
                  <option value="">Any number</option>
                  {Array.from({ length: site.maxGuestsInSearch }, (_, i) => i + 1).map((n) => (
                    <option key={n} value={n}>
                      {n} {n === 1 ? "guest" : "guests"}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Price a night">
              {(p) => (
                <select {...p} value={maxPrice} onChange={(e) => update({ max_price: e.target.value })}>
                  <option value="">Any price</option>
                  {PRICE_LIMITS.map((n) => (
                    <option key={n} value={n}>
                      Up to {money(n)}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Sort by">
              {(p) => (
                <select {...p} value={sort} onChange={(e) => update({ sort: e.target.value === "recommended" ? null : e.target.value })}>
                  {SORTS.map((s) => (
                    <option key={s.value} value={s.value}>
                      {s.label}
                    </option>
                  ))}
                </select>
              )}
            </Field>
          </div>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <label className="check">
              <input
                type="checkbox"
                checked={availableOnly}
                disabled={!datesApplied}
                onChange={(e) => update({ available_only: e.target.checked ? "1" : null })}
              />
              Only show rooms free on my dates
            </label>
            {filtersOn && (
              <button type="button" className="btn btn-plain" onClick={() => setParams(new URLSearchParams(), { replace: true })}>
                Clear all filters
              </button>
            )}
          </div>
          {dateProblem && (checkIn || checkOut) && (
            <p className="field-error" role="alert">
              {dateProblem}
            </p>
          )}
        </form>

        <div className="results-bar" aria-live="polite">
          <p className="strong">
            {rooms.isPending ? "Looking for rooms…" : plural(list.length, "room")}
            {datesApplied && <span className="muted"> for {formatRange(checkIn, checkOut)}</span>}
          </p>
          {rooms.isFetching && !rooms.isPending && <span className="muted small">Updating…</span>}
        </div>

        {rooms.isPending && <Loading label="Loading rooms…" />}
        {rooms.isError && <ErrorNote message="We could not load the rooms." onRetry={() => rooms.refetch()} />}
        {rooms.data && list.length === 0 && (
          <div className="empty">
            <p className="h4">No rooms match these filters</p>
            <p className="muted" style={{ marginTop: 8 }}>
              Try other dates, fewer guests or a higher price.
            </p>
          </div>
        )}

        {list.map((room) => {
          const a = room.availability;
          const stayParams = new URLSearchParams({ room: room.slug });
          if (datesApplied) {
            stayParams.set("check_in", checkIn);
            stayParams.set("check_out", checkOut);
          }
          if (guests) stayParams.set("guests", guests);
          return (
            <article key={room.id} className="room-row">
              <Link to={`/rooms/${room.slug}`} tabIndex={-1} aria-hidden="true">
                <RoomVisual images={room.images} kind={room.kind} name={room.name} />
              </Link>
              <div className="body">
                <div className="row" style={{ justifyContent: "space-between", alignItems: "baseline" }}>
                  <h2 className="h3">
                    <Link to={`/rooms/${room.slug}`} style={{ textDecoration: "none" }}>
                      {room.name}
                    </Link>
                  </h2>
                  {a ? (
                    <p className="price">
                      {a.offers.length > 0 && a.regular_total != null && a.regular_total > a.total_price && (
                        <s className="muted" style={{ marginRight: 8 }}>
                          {money(a.regular_total)}
                        </s>
                      )}
                      <strong>{money(a.total_price)}</strong> for {plural(a.nights, "night")}
                    </p>
                  ) : (
                    <p className="price">
                      <NightlyPrice base={room.price_per_night} offers={room.offers} /> a night
                    </p>
                  )}
                </div>
                <div className="meta">
                  <span>Sleeps {room.capacity}</span>
                  {room.beds && <span>{room.beds}</span>}
                  {room.size_sqm && <span>{room.size_sqm} m²</span>}
                </div>
                {room.summary && <p className="muted">{room.summary}</p>}
                {room.amenities.length > 0 && (
                  <ul className="tags" aria-label="Amenities">
                    {room.amenities.slice(0, 5).map((item) => (
                      <li key={item} className="tag">
                        {item}
                      </li>
                    ))}
                  </ul>
                )}
                {a && a.offers.length > 0 && (
                  <p className="offer-note">
                    <span className="offer-tag">Special price</span> {a.offers.join(", ")} applies to your dates ({money(a.average_per_night)} a night on average)
                  </p>
                )}
                {!a && room.offers.length > 0 && <OfferList offers={room.offers} />}
                {a && a.available && (
                  <p className="availability ok">
                    {a.units_left <= 2 ? `Free on your dates. Only ${a.units_left} left.` : "Free on your dates."}
                  </p>
                )}
                {a && !a.available && <FreeAgainNote info={a} />}
                <div className="actions">
                  {(!a || a.available) && (
                    <Link to={`/book?${stayParams}`} className="btn btn-dark">
                      Book this room
                    </Link>
                  )}
                  {a && !a.available && a.next_check_in && a.next_check_out && (
                    <Link to={`/book?${laterParams(stayParams, a.next_check_in, a.next_check_out)}`} className="btn btn-dark">
                      Book {formatRange(a.next_check_in, a.next_check_out)}
                    </Link>
                  )}
                  <Link to={`/rooms/${room.slug}`} className="btn btn-outline">
                    See room details
                  </Link>
                </div>
              </div>
            </article>
          );
        })}
      </section>
    </>
  );
}
