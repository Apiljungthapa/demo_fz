/** Dates travel as "YYYY-MM-DD" strings (normal calendar) and are read as local calendar days. People see them in the Nepali calendar. */

import { MONTHS_NP, WEEKDAYS_NP, bsFromJsDate, np, toBS } from "./nepali";

export function toISO(d: Date): string {
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${m}-${day}`;
}

export function parseISO(iso: string): Date {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, (m || 1) - 1, d || 1);
}

export function isISODate(value: string | null | undefined): value is string {
  return !!value && /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(parseISO(value).getTime());
}

export function todayISO(): string {
  return toISO(new Date());
}

export function addDays(iso: string, days: number): string {
  const d = parseISO(iso);
  d.setDate(d.getDate() + days);
  return toISO(d);
}

export function nightsBetween(checkIn: string, checkOut: string): number {
  const ms = parseISO(checkOut).getTime() - parseISO(checkIn).getTime();
  return Math.round(ms / 86_400_000);
}

/* Everything shown to people is in the Nepali calendar (Bikram Sambat), in Nepali script. */

/** "शनिबार, ४ पौष २०८३" */
export function formatDate(iso: string): string {
  const b = toBS(iso);
  return `${WEEKDAYS_NP[parseISO(iso).getDay()]}, ${np(b.day)} ${MONTHS_NP[b.month]} ${np(b.year)}`;
}

/** "४ पौष" */
export function formatShort(iso: string): string {
  const b = toBS(iso);
  return `${np(b.day)} ${MONTHS_NP[b.month]}`;
}

/** "४ पौष २०८३" */
export function formatMedium(iso: string): string {
  return `${formatShort(iso)} ${np(toBS(iso).year)}`;
}

/** "४ पौष – ७ पौष २०८३" */
export function formatRange(checkIn: string, checkOut: string): string {
  return `${formatShort(checkIn)} – ${formatMedium(checkOut)}`;
}

/** "४ – ७ पौष" or "२८ पौष – २ माघ": for tight spaces where the year is obvious. */
export function formatCompactRange(checkIn: string, checkOut: string): string {
  const a = toBS(checkIn);
  const b = toBS(checkOut);
  if (a.month === b.month && a.year === b.year) return `${np(a.day)} – ${formatShort(checkOut)}`;
  return `${formatShort(checkIn)} – ${formatShort(checkOut)}`;
}

function clock(d: Date): string {
  return np(`${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`);
}

/** "४ पौष, ०८:५८" */
export function formatShortDateTime(isoDateTime: string): string {
  const d = new Date(isoDateTime);
  const b = bsFromJsDate(d);
  return `${np(b.day)} ${MONTHS_NP[b.month]}, ${clock(d)}`;
}

/** A full timestamp from the API, in the viewer's time zone: "४ पौष २०८३, ०८:५८" */
export function formatDateTime(isoDateTime: string): string {
  const d = new Date(isoDateTime);
  const b = bsFromJsDate(d);
  return `${np(b.day)} ${MONTHS_NP[b.month]} ${np(b.year)}, ${clock(d)}`;
}

/** Check the dates a guest picked. Returns a message, or null when fine. */
export function stayProblem(checkIn: string, checkOut: string): string | null {
  if (!isISODate(checkIn) || !isISODate(checkOut)) return "Choose a check-in and a check-out date.";
  if (checkIn < todayISO()) return "Check-in cannot be in the past.";
  if (checkOut <= checkIn) return "Check-out must be at least one day after check-in.";
  return null;
}
