import { useEffect, useState } from "react";
import { todayISO } from "../lib/dates";
import { BS_FIRST_YEAR, BS_LAST_YEAR, MONTHS_NP, daysInBSMonth, fromBS, np, toBS } from "../lib/nepali";

interface Props {
  /** The date as "YYYY-MM-DD" (normal calendar), or "" for none. */
  value: string;
  onChange: (value: string) => void;
  /** Earliest date that can be chosen, as "YYYY-MM-DD". */
  min?: string;
  required?: boolean;
  id?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean | "true" | "false";
}

/**
 * A date picker for the Nepali calendar (Bikram Sambat): day, month and year lists.
 * Browsers only offer the Gregorian calendar in <input type="date">, so this replaces it.
 */
export function DateInput({ value, onChange, min, required, id, ...aria }: Props) {
  const initial = value ? toBS(value) : null;
  const [parts, setParts] = useState({ y: initial?.year ?? 0, m: initial ? initial.month : -1, d: initial?.day ?? 0 });

  useEffect(() => {
    if (value) {
      const b = toBS(value);
      setParts({ y: b.year, m: b.month, d: b.day });
    } else if (parts.y && parts.m >= 0 && parts.d) {
      setParts({ y: 0, m: -1, d: 0 });
    }
    // Only follow the outside value; local half-finished choices stay as they are.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);

  const minBS = min ? toBS(min) : null;
  const thisYear = toBS(todayISO()).year;
  const firstYear = Math.max(BS_FIRST_YEAR, minBS ? minBS.year : thisYear - 3);
  const lastYear = Math.min(BS_LAST_YEAR, Math.max(thisYear + 2, firstYear));
  const years = Array.from({ length: lastYear - firstYear + 1 }, (_, i) => firstYear + i);

  function commit(next: { y: number; m: number; d: number }) {
    if (next.y && next.m >= 0 && next.d) {
      const day = Math.min(next.d, daysInBSMonth(next.y, next.m));
      setParts({ ...next, d: day });
      onChange(fromBS({ year: next.y, month: next.m, day }));
    } else {
      setParts(next);
      if (!next.y && next.m < 0 && !next.d) onChange("");
    }
  }

  const tooEarly = (y: number, m: number, d: number) => !!min && fromBS({ year: y, month: m, day: d }) < min;
  const year = parts.y || years[0];
  const monthLength = parts.m >= 0 ? daysInBSMonth(year, parts.m) : 32;

  return (
    <div className="date-input" role="group">
      <select id={id} {...aria} aria-label="Day" className={parts.d ? "" : "is-empty"} value={parts.d || ""} required={required} onChange={(e) => commit({ ...parts, d: Number(e.target.value) })}>
        <option value="">दिन</option>
        {Array.from({ length: monthLength }, (_, i) => i + 1).map((d) => (
          <option key={d} value={d} disabled={parts.y > 0 && parts.m >= 0 && tooEarly(parts.y, parts.m, d)}>
            {np(d)}
          </option>
        ))}
      </select>
      <select aria-label="Month" className={parts.m >= 0 ? "" : "is-empty"} value={parts.m >= 0 ? parts.m : ""} required={required} onChange={(e) => commit({ ...parts, m: e.target.value === "" ? -1 : Number(e.target.value) })}>
        <option value="">महिना</option>
        {MONTHS_NP.map((name, m) => (
          <option key={name} value={m} disabled={parts.y > 0 && tooEarly(parts.y, m, daysInBSMonth(parts.y, m))}>
            {name}
          </option>
        ))}
      </select>
      <select aria-label="Year" className={parts.y ? "" : "is-empty"} value={parts.y || ""} required={required} onChange={(e) => commit({ ...parts, y: Number(e.target.value) })}>
        <option value="">साल</option>
        {years.map((y) => (
          <option key={y} value={y}>
            {np(y)}
          </option>
        ))}
      </select>
    </div>
  );
}

