/**
 * Bikram Sambat (the Nepali calendar). The API and database keep normal "YYYY-MM-DD" dates;
 * everything a person sees or types goes through here.
 */

import NepaliDate, { dateConfigMap } from "nepali-date-converter";
import { parseISO, toISO } from "./dates";

export const MONTHS_NP = ["बैशाख", "जेठ", "असार", "श्रावण", "भाद्र", "आश्विन", "कार्तिक", "मंसिर", "पौष", "माघ", "फाल्गुन", "चैत्र"];
export const WEEKDAYS_NP = ["आइतबार", "सोमबार", "मंगलबार", "बुधबार", "बिहिबार", "शुक्रबार", "शनिबार"];

const DIGITS = "०१२३४५६७८९";

/** 2083 -> "२०८३" */
export function np(value: number | string): string {
  return String(value).replace(/\d/g, (d) => DIGITS[Number(d)]);
}

export interface BSDate {
  year: number;
  month: number; // 0-11, Baisakh = 0
  day: number;
}

export const BS_FIRST_YEAR = 2000;
export const BS_LAST_YEAR = 2090;

export function toBS(iso: string): BSDate {
  const n = new NepaliDate(parseISO(iso));
  return { year: n.getYear(), month: n.getMonth(), day: n.getDate() };
}

export function fromBS({ year, month, day }: BSDate): string {
  return toISO(new NepaliDate(year, month, day).toJsDate());
}

export function daysInBSMonth(year: number, month: number): number {
  const months = dateConfigMap[year as keyof typeof dateConfigMap];
  return months ? (Object.values(months)[month] as number) : 30;
}

export function bsFromJsDate(d: Date): BSDate {
  const n = new NepaliDate(d);
  return { year: n.getYear(), month: n.getMonth(), day: n.getDate() };
}
