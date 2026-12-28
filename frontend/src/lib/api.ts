const BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  fieldErrors: Record<string, string>;

  constructor(status: number, message: string, fieldErrors: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.fieldErrors = fieldErrors;
  }
}

// ----- Admin login -------------------------------------------------------
//
// The login is a cookie the server sets (HttpOnly, so scripts on this page cannot read it).
// The browser sends it by itself. For changes (POST, PUT, PATCH, DELETE) the page also sends back
// the random value from the "forthpos_csrf_<role>" cookie in a header, which proves the request comes from this site.

export type PortalName = "admin" | "staff";
import { STAFF_LOGIN } from "../config/admin";

const TAB_PORTAL_KEY = "forthpos-tab-portal"; // per tab: the owner and the front desk can be open in two tabs of one browser
const LAST_PORTAL_KEY = "forthpos-portal"; // per browser: the last one that logged in

/** Which login this tab acts as. A new tab opened on the staff login page is the front desk; any other new tab uses the last login made in this browser. The choice is kept for the life of the tab. */
export function currentPortal(): PortalName {
  const own = sessionStorage.getItem(TAB_PORTAL_KEY);
  if (own === "admin" || own === "staff") return own;
  const first: PortalName = location.pathname.startsWith(STAFF_LOGIN) ? "staff" : localStorage.getItem(LAST_PORTAL_KEY) === "staff" ? "staff" : "admin";
  sessionStorage.setItem(TAB_PORTAL_KEY, first);
  return first;
}

export function setTabPortal(portal: PortalName): void {
  sessionStorage.setItem(TAB_PORTAL_KEY, portal);
  localStorage.setItem(LAST_PORTAL_KEY, portal);
}

const csrfCookie = () => `forthpos_csrf_${currentPortal()}`;
export const SESSION_ENDED = "forthpos-session-ended";

/** True while a login cookie pair is present in this browser (the readable half of it). */
export function hasSessionMarker(): boolean {
  return document.cookie.split("; ").some((c) => c.startsWith(`${csrfCookie()}=`));
}

function csrfToken(): string {
  const name = csrfCookie();
  const found = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return found ? decodeURIComponent(found.slice(name.length + 1)) : "";
}

// ----- Requests ----------------------------------------------------------

type Query = Record<string, string | number | boolean | null | undefined>;

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  form?: FormData;
  query?: Query;
  signal?: AbortSignal;
}

export function buildUrl(path: string, query?: Query): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  const qs = params.toString();
  return `${BASE}${path}${qs ? `?${qs}` : ""}`;
}

/** Turn a /media/... path from the API into a URL the browser can load. */
export function mediaUrl(path: string): string {
  return path.startsWith("http") ? path : `${BASE}${path}`;
}

async function readError(res: Response): Promise<ApiError> {
  let message = "Something went wrong. Please try again.";
  let fieldErrors: Record<string, string> = {};
  try {
    const data = await res.json();
    if (typeof data.detail === "string") message = data.detail;
    if (data.errors && typeof data.errors === "object") fieldErrors = data.errors;
  } catch {
    if (res.status === 413) message = "The file is too large.";
  }
  if (res.status >= 500 && message.startsWith("Something")) {
    message = "The server had a problem. Please try again in a moment.";
  }
  return new ApiError(res.status, message, fieldErrors);
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const method = options.method ?? "GET";
  if (path.startsWith("/api/admin")) {
    headers["X-Portal"] = currentPortal();
    if (method !== "GET") headers["X-CSRF-Token"] = csrfToken();
  }

  let body: BodyInit | undefined;
  if (options.form) {
    body = options.form;
  } else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }

  let res: Response;
  try {
    res = await fetch(buildUrl(path, options.query), {
      method,
      headers,
      body,
      signal: options.signal,
      credentials: "same-origin",
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiError(0, "We could not reach the server. Check your internet connection and try again.");
  }

  if (!res.ok) {
    const error = await readError(res);
    if (res.status === 401 && path.startsWith("/api/admin") && !path.endsWith("/login")) {
      window.dispatchEvent(new Event(SESSION_ENDED));
    }
    throw error;
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Download a file from an admin endpoint. */
export async function downloadFile(path: string, query: Query, fallbackName: string): Promise<void> {
  const res = await fetch(buildUrl(path, query), { credentials: "same-origin", headers: { "X-Portal": currentPortal() } });
  if (!res.ok) throw await readError(res);
  const blob = await res.blob();
  const disposition = res.headers.get("Content-Disposition") ?? "";
  const name = /filename="?([^"]+)"?/.exec(disposition)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  return "Something went wrong. Please try again.";
}
