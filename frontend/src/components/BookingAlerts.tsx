import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { ADMIN } from "../config/admin";
import { api } from "../lib/api";
import { can, useAuth } from "../lib/auth";
import { useLiveStatus } from "../lib/live";
import { formatRange } from "../lib/dates";
import { money, plural } from "../lib/format";
import type { BookingAlerts as Alerts, NewBookingAlert } from "../lib/types";
import { OPS } from "../ops/paths";

/** Who is told about new website bookings: anyone with Rooms, Front desk or Bookings ticked (the server decides too). */
export function canSeeBookingAlerts(admin: Parameters<typeof can>[0]): boolean {
  return can(admin, "rooms") || can(admin, "frontdesk") || can(admin, "bookings");
}

const seenKey = (id: number | undefined) => `forthpos-last-booking-${id}`; // per tab: a new tab starts from now and does not replay old bookings

/** Waiting bookings and the newest booking. One shared question for the pop-up and the number next to "Bookings".
 * The live connection asks it again the moment a guest books; asking now and then is only a safety net (mostly for
 * when the live connection is down). */
export function useBookingAlerts() {
  const { admin } = useAuth();
  const live = useLiveStatus();
  return useQuery({
    queryKey: ["admin", "booking-alerts"],
    queryFn: () => {
      const seen = sessionStorage.getItem(seenKey(admin?.id));
      return api<Alerts>("/api/admin/alerts/bookings", { query: seen === null ? {} : { after_id: Number(seen) } });
    },
    enabled: canSeeBookingAlerts(admin),
    refetchInterval: live ? 60_000 : 15_000,
    refetchIntervalInBackground: true, // a tab on the side still updates its title and badge
  });
}

function beep() {
  try {
    const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new Ctx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.value = 880;
    gain.gain.setValueAtTime(0.0001, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.25, ctx.currentTime + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.5);
    osc.connect(gain).connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.5);
    osc.onended = () => void ctx.close();
  } catch {
    /* the browser may not allow a sound before the first click; the pop-up still shows */
  }
}

const BASE_TITLE = document.title;

/** The "new website booking" pop-ups, shown on every admin screen to the people who look after rooms. */
export function BookingAlerts() {
  const { admin } = useAuth();
  const key = seenKey(admin?.id);
  const [shown, setShown] = useState<NewBookingAlert[]>([]);
  const [extra, setExtra] = useState(0);
  const handled = useRef(0);
  const { data } = useBookingAlerts();

  useEffect(() => {
    if (!data) return;
    if (sessionStorage.getItem(key) === null) {
      // the first look: remember where things stand, tell nobody about older bookings
      sessionStorage.setItem(key, String(data.latest_id));
      handled.current = data.latest_id;
      return;
    }
    if (!data.new.length || data.latest_id <= handled.current) return;
    handled.current = data.latest_id;
    setShown((all) => [...data.new.filter((n) => !all.some((a) => a.id === n.id)), ...all].slice(0, 4));
    setExtra((x) => x + Math.max(0, data.new_count - data.new.length));
    sessionStorage.setItem(key, String(data.latest_id));
    beep();
  }, [data, key]);

  // The browser tab says there is something new, even when another tab is in front.
  useEffect(() => {
    document.title = shown.length ? `(${shown.length + extra}) New booking · ${BASE_TITLE}` : BASE_TITLE;
    return () => {
      document.title = BASE_TITLE;
    };
  }, [shown.length, extra]);

  if (!shown.length) return null;
  const target = can(admin, "bookings") ? `${ADMIN}/bookings` : can(admin, "frontdesk") ? OPS.rooms : `${ADMIN}/rooms`;
  const close = (id: number) => setShown((all) => all.filter((a) => a.id !== id));
  const closeAll = () => {
    setShown([]);
    setExtra(0);
  };

  return (
    <div className="booking-alerts" role="alert" aria-live="assertive">
      {shown.map((b) => (
        <div className="booking-alert" key={b.id}>
          <div className="booking-alert-head">
            <strong>New website booking</strong>
            <button type="button" aria-label="Dismiss" onClick={() => close(b.id)}>
              ×
            </button>
          </div>
          <div className="booking-alert-body">
            <span className="who">{b.guest_name}</span>
            <span>
              {b.room_name} · {plural(b.guests, "guest")}
            </span>
            <span>
              {formatRange(b.check_in, b.check_out)} · {plural(b.nights, "night")} · {money(b.total_amount)}
            </span>
            <span className="ref">{b.reference} · waiting for approval</span>
          </div>
          <Link className="btn btn-primary btn-sm" to={target} onClick={() => close(b.id)}>
            Open bookings
          </Link>
        </div>
      ))}
      {extra > 0 && <div className="booking-alert more">+ {plural(extra, "more booking")} came in</div>}
      {shown.length + (extra > 0 ? 1 : 0) > 1 && (
        <button type="button" className="btn btn-ghost btn-sm" onClick={closeAll}>
          Dismiss all
        </button>
      )}
    </div>
  );
}
