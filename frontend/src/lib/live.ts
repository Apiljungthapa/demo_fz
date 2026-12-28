import { useEffect, useRef, useState } from "react";
import { currentPortal } from "./api";

/**
 * Live updates from the server over one WebSocket per tab (see backend app/services/live.py).
 *
 * - "booking.new": a guest has just booked on the website (sent only to people who look after rooms).
 * - "changed": something changed in these parts; screens showing them fetch again. The parts (see backend
 *   app/services/live.py, PATH_TOPICS): bookings, rooms (front desk: rooms, stays, room bills), roomtypes, prices,
 *   pos (restaurant orders and tables), menu, stock, payroll, biometric, staff, gallery, settings, and "*" (everything).
 *   After a lost connection comes back, a "changed" with topic "*" is sent here, because changes may have been missed.
 *
 * The socket uses the same login cookie as every other request. It reconnects by itself (waiting longer after each
 * failure, up to 30 s) and stops when the server says the login has ended.
 */
export type LiveMessage =
  | { type: "hello"; booking_alerts: boolean }
  | { type: "booking.new" }
  | { type: "changed"; topics: string[] }
  | { type: "pong" };

type Listener = (msg: LiveMessage) => void;

const BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");
const LOGIN_ENDED = 4401;

const listeners = new Set<Listener>();
const statusListeners = new Set<(connected: boolean) => void>();
let socket: WebSocket | null = null;
let users = 0; // screens that want the connection (the layout of the admin panel)
let failures = 0;
let everConnected = false;
let connected = false;
let retryTimer: ReturnType<typeof setTimeout> | undefined;
let pingTimer: ReturnType<typeof setInterval> | undefined;

function socketUrl(): string {
  const origin = BASE.startsWith("http") ? BASE.replace(/^http/, "ws") : `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${BASE}`;
  return `${origin}/api/admin/live?portal=${currentPortal()}`;
}

function setConnected(value: boolean) {
  connected = value;
  statusListeners.forEach((fn) => fn(value));
}

function emit(msg: LiveMessage) {
  listeners.forEach((fn) => {
    try {
      fn(msg);
    } catch {
      /* one screen's mistake must not stop the others hearing the news */
    }
  });
}

function open() {
  if (socket || users === 0) return;
  clearTimeout(retryTimer);
  let ws: WebSocket;
  try {
    ws = new WebSocket(socketUrl());
  } catch {
    retry();
    return;
  }
  socket = ws;
  ws.onopen = () => {
    failures = 0;
    setConnected(true);
    if (everConnected) emit({ type: "changed", topics: ["*"] }); // back after a gap: fetch everything again
    everConnected = true;
    pingTimer = setInterval(() => ws.readyState === WebSocket.OPEN && ws.send("ping"), 30_000);
  };
  ws.onmessage = (event) => {
    try {
      emit(JSON.parse(String(event.data)) as LiveMessage);
    } catch {
      /* not a message of ours */
    }
  };
  ws.onclose = (event) => {
    if (socket !== ws) return; // an old socket closing late: a newer one is already in use
    clearInterval(pingTimer);
    socket = null;
    setConnected(false);
    if (event.code !== LOGIN_ENDED) retry();
  };
}

function retry() {
  if (users === 0) return;
  clearTimeout(retryTimer);
  const wait = Math.min(30_000, 1000 * 2 ** failures++);
  retryTimer = setTimeout(open, wait);
}

function reconnectNow() {
  if (users > 0 && !socket) {
    failures = 0;
    open();
  }
}

if (typeof window !== "undefined") {
  window.addEventListener("online", reconnectNow);
  document.addEventListener("visibilitychange", () => !document.hidden && reconnectNow());
}

function start() {
  users += 1;
  open();
}

function stop() {
  users = Math.max(0, users - 1);
  if (users === 0) {
    clearTimeout(retryTimer);
    clearInterval(pingTimer);
    everConnected = false;
    const old = socket;
    socket = null;
    if (old) {
      old.onclose = null;
      old.onmessage = null;
      old.close(1000);
    }
    setConnected(false);
  }
}

/** Whether live updates are arriving right now (outside React; screens use useLiveStatus). */
export function isLiveConnected(): boolean {
  return connected;
}

/** Listen to live messages outside React (returns the function that stops listening). */
export function onLive(fn: Listener): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** Keep the live connection open while this component is shown (and the person is logged in). Returns whether it is connected. */
export function useLiveConnection(enabled: boolean): boolean {
  const on = useLiveStatus();
  useEffect(() => {
    if (!enabled) return;
    start();
    return stop;
  }, [enabled]);
  return on;
}

/** Whether live updates are arriving right now. */
export function useLiveStatus(): boolean {
  const [on, setOn] = useState(connected);
  useEffect(() => {
    statusListeners.add(setOn);
    setOn(connected);
    return () => {
      statusListeners.delete(setOn);
    };
  }, []);
  return on;
}

/** Run `handler` for every live message while the component is shown. */
export function useLive(handler: Listener): void {
  const ref = useRef(handler);
  ref.current = handler;
  useEffect(() => onLive((msg) => ref.current(msg)), []);
}

/** True when a "changed" message concerns one of these parts. */
export function touches(msg: LiveMessage, topics: string[]): boolean {
  return msg.type === "changed" && (msg.topics.includes("*") || msg.topics.some((t) => topics.includes(t)));
}

/** The admin panel's data (react-query keys ["admin", name, ...]) and the parts whose changes make it out of date. */
const QUERY_TOPICS: Record<string, string[]> = {
  "booking-alerts": ["bookings"],
  bookings: ["bookings", "rooms"],
  booking: ["bookings", "rooms"],
  "booking-rooms": ["bookings", "rooms", "settings"],
  "booking-detail": ["bookings", "rooms", "settings"],
  summary: ["bookings", "rooms", "roomtypes"],
  charts: ["bookings", "rooms", "roomtypes"],
  "biz-today": ["bookings", "rooms", "pos", "stock"],
  rooms: ["roomtypes", "prices", "bookings"],
  room: ["roomtypes", "prices", "bookings"],
  rates: ["prices", "roomtypes"],
  gallery: ["gallery"],
  "bill-cancels": ["pos", "rooms"],
  menu: ["menu"],
  "dish-stock": ["menu", "stock"],
  "stock-items": ["stock"],
  "stock-meta": ["stock"],
  staff: ["staff"],
  me: ["staff"],
};

/** Whether the admin-panel data under this key should be fetched again after a live message. */
export function queryIsStale(msg: LiveMessage, key: string): boolean {
  if (msg.type !== "changed") return false;
  if (key === "audit") return true; // the activity log: every change is written there
  return touches(msg, QUERY_TOPICS[key] ?? []);
}
