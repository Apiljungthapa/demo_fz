import { formatMedium, formatRange, todayISO } from "../lib/dates";
import { money, plural } from "../lib/format";
import type { NightPrice, RoomOffer } from "../lib/types";

/** The special price that is running today, if there is one. */
export function runningOffer(offers: RoomOffer[] | undefined): RoomOffer | undefined {
  const today = todayISO();
  return offers?.find((o) => o.start_date <= today && today <= o.end_date);
}

/** The price of a room per night: the special price when one is running today (with the usual price crossed out), else the usual price. */
export function NightlyPrice({ base, offers }: { base: number; offers: RoomOffer[] }) {
  const live = runningOffer(offers);
  if (!live) return <strong>{money(base)}</strong>;
  return (
    <>
      {live.price_per_night < base && <s className="was-price">{money(base)}</s>}
      <strong>{money(live.price_per_night)}</strong>
    </>
  );
}

/** The special prices of a room as small offer cards: name, price and dates. One that is running today is marked "Special price now". */
export function OfferList({ offers }: { offers: RoomOffer[] }) {
  if (offers.length === 0) return null;
  const today = todayISO();
  return (
    <ul className="offer-list" aria-label="Special prices">
      {offers.map((o) => {
        const live = o.start_date <= today && today <= o.end_date;
        return (
          <li key={`${o.name}-${o.start_date}`} className={`offer-card${live ? " live" : ""}`}>
            <span className="offer-tag">{live ? "Special price now" : "Special price"}</span>
            <span className="offer-main">
              <strong className="offer-name">{o.name}</strong>
              <span className="offer-price">
                {money(o.price_per_night)}
                <small> a night</small>
              </span>
            </span>
            <span className="offer-dates">{live ? `Until ${formatMedium(o.end_date)}` : o.start_date === o.end_date ? formatMedium(o.start_date) : formatRange(o.start_date, o.end_date)}</span>
          </li>
        );
      })}
    </ul>
  );
}

/** "3 nights × Rs 1,800 (Dashain)" and "2 nights × Rs 2,500": the nights of a stay grouped by price. Shown only when a special price applies. */
export function NightLines({ nightly }: { nightly: NightPrice[] }) {
  if (!nightly.some((n) => n.offer)) return null;
  const groups: { price: number; offer: string | null; nights: number }[] = [];
  for (const n of nightly) {
    const last = groups[groups.length - 1];
    if (last && last.price === n.price && last.offer === n.offer) last.nights += 1;
    else groups.push({ price: n.price, offer: n.offer, nights: 1 });
  }
  return (
    <ul className="price-lines" style={{ marginBottom: 12 }}>
      {groups.map((g, i) => (
        <li key={i}>
          <span>
            {plural(g.nights, "night")} × {money(g.price)}
            {g.offer ? ` (${g.offer})` : ""}
          </span>
          <span className="num">{money(g.price * g.nights)}</span>
        </li>
      ))}
    </ul>
  );
}
