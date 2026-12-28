import type { ReactNode } from "react";
import { addDays, formatRange, formatShort, nightsBetween } from "../lib/dates";
import { plural } from "../lib/format";

/** What the server says about a sold-out stay: the full nights, and the next stay of the same length that is free. */
export interface FreeAgainInfo {
  full_nights: string[];
  next_check_in: string | null;
  next_check_out: string | null;
}

/** "९ – ११ पौष, १४ पौष": runs of nights in a row read as one span. */
function nightList(days: string[]): string {
  const runs: [string, string][] = [];
  for (const d of days) {
    const last = runs[runs.length - 1];
    if (last && addDays(last[1], 1) === d) last[1] = d;
    else runs.push([d, d]);
  }
  const shown = runs.slice(0, 3).map(([a, b]) => (a === b ? formatShort(a) : `${formatShort(a)} – ${formatShort(b)}`));
  return shown.join(", ") + (runs.length > 3 ? " …" : "");
}

/**
 * Tells the guest which nights are sold out and from which date the room is free again,
 * with an optional button (passed in) to switch to those dates.
 */
export function FreeAgainNote({ info, action, compact = false }: { info: FreeAgainInfo; action?: ReactNode; compact?: boolean }) {
  const { full_nights, next_check_in, next_check_out } = info;
  const nights = next_check_in && next_check_out ? nightsBetween(next_check_in, next_check_out) : 0;
  return (
    <div className="free-again">
      <p className="availability no">
        {full_nights.length > 0
          ? `Fully booked on the ${full_nights.length === 1 ? "night" : "nights"} of ${nightList(full_nights)}.`
          : "Fully booked on your dates."}
      </p>
      {next_check_in && next_check_out ? (
        <p>
          Free again from <strong>{formatShort(next_check_in)}</strong>
          {compact ? "" : ` — ${plural(nights, "night")}, ${formatRange(next_check_in, next_check_out)}`}.
        </p>
      ) : (
        <p className="muted">No free dates for a stay this long in the next few months. Try a shorter stay or another room.</p>
      )}
      {next_check_in && next_check_out && action}
    </div>
  );
}
