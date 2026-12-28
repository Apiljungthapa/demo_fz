import { site } from "../config/site";
import type { BookingStatus } from "./types";

const whole = new Intl.NumberFormat(site.locale, { maximumFractionDigits: 0 });
const cents = new Intl.NumberFormat(site.locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function money(value: number): string {
  const n = Number(value) || 0;
  return `${site.currencyLabel} ${Number.isInteger(n) ? whole.format(n) : cents.format(n)}`;
}

export function compactMoney(value: number): string {
  const n = Number(value) || 0;
  if (Math.abs(n) >= 10_000_000) return `${site.currencyLabel} ${(n / 10_000_000).toFixed(1).replace(/\.0$/, "")}Cr`;
  if (Math.abs(n) >= 100_000) return `${site.currencyLabel} ${(n / 100_000).toFixed(1).replace(/\.0$/, "")}L`;
  if (Math.abs(n) >= 1_000) return `${site.currencyLabel} ${(n / 1_000).toFixed(1).replace(/\.0$/, "")}K`;
  return money(n);
}

export function count(value: number): string {
  return whole.format(value);
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${count(n)} ${n === 1 ? one : many}`;
}

const WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve"];

export function numberWord(n: number): string {
  return WORDS[n] ?? count(n);
}

export const STATUS_LABEL: Record<BookingStatus, string> = {
  pending: "Pending",
  confirmed: "Confirmed",
  checked_in: "Checked in",
  checked_out: "Checked out",
  cancelled: "Cancelled",
  no_show: "No-show",
};

export const STATUS_ACTION: Record<BookingStatus, string> = {
  pending: "Move back to pending",
  confirmed: "Confirm booking",
  checked_in: "Mark as checked in",
  checked_out: "Mark as checked out",
  cancelled: "Cancel booking",
  no_show: "Mark as no-show",
};

/** Where a booking came from (the website, or taken by the front desk). */
export const SOURCE_LABEL: Record<string, string> = {
  website: "Website",
  phone: "Phone call",
  walk_in: "Walk-in (booked at the desk)",
  email: "Email / message",
  agent: "Travel agent / company",
  other: "Other",
};

/** Half-hour times from early morning to late night ("06:00" … "23:30"), for arrival and leaving times. */
export const HALF_HOURS = Array.from({ length: 36 }, (_, i) => `${String(6 + Math.floor(i / 2)).padStart(2, "0")}:${i % 2 ? "30" : "00"}`);

/** "14:00" -> "2:00 PM" ("" stays ""). */
export function clock(hhmm: string): string {
  if (!hhmm) return "";
  const [h, m] = hhmm.split(":").map(Number);
  return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h >= 12 ? "PM" : "AM"}`;
}

export const KIND_LABEL: Record<string, string> = {
  single: "Single",
  double: "Double",
  twin: "Twin",
  family: "Family",
  suite: "Suite",
  other: "Other",
};
