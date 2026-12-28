import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { PoweredBy } from "../components/PoweredBy";
import { Logo } from "../components/Logo";
import { BookingAlerts, canSeeBookingAlerts, useBookingAlerts } from "../components/BookingAlerts";
import { RequireAdmin, can, homePath, loginPath, useAuth } from "../lib/auth";
import { api } from "../lib/api";
import { queryIsStale, useLive, useLiveConnection, useLiveStatus } from "../lib/live";
import "../styles/admin.css";
import { ADMIN } from "../config/admin";
import { OPS } from "../ops/paths";

// perm: the part that has to be ticked for the person. who: only for the two dashboards (the owner's website dashboard, and today's numbers for everyone else).
type NavItem = { to: string; label: string; icon: string; perm: string; group: string; end?: boolean; who?: "admin" | "staff" };

const CANCELS = "pos|frontdesk|reports|cancelbills"; // whoever works with bills

const NAV: NavItem[] = [
  { to: ADMIN, label: "Dashboard", icon: "home", end: true, perm: "dashboard", who: "admin", group: "Overview" },
  { to: OPS.business, label: "Dashboard", icon: "home", perm: "dashboard", who: "staff", group: "Overview" },
  { to: OPS.reports, label: "Reports", icon: "chart", perm: "reports", group: "Overview" },
  { to: ADMIN + "/bookings", label: "Bookings", icon: "calendar", perm: "bookings", group: "Daily work" },
  { to: OPS.rooms, label: "Front desk", icon: "bed", perm: "frontdesk", group: "Daily work" },
  { to: OPS.pos, label: "Restaurant", icon: "utensils", perm: "pos", group: "Daily work" },
  { to: OPS.cancels, label: "Bill cancellations", icon: "ban", perm: CANCELS, group: "Daily work" },
  { to: OPS.kitchen, label: "Kitchen", icon: "flame", perm: "kitchen", group: "Daily work" },
  { to: OPS.stock, label: "Stock", icon: "box", perm: "stock", group: "Daily work" },
  { to: ADMIN + "/rooms", label: "Room types", icon: "bed", perm: "rooms", group: "Hotel" },
  { to: ADMIN + "/prices", label: "Prices", icon: "tag", perm: "prices", group: "Hotel" },
  { to: ADMIN + "/gallery", label: "Gallery", icon: "image", perm: "gallery", group: "Hotel" },
  { to: ADMIN + "/menu", label: "Menu", icon: "utensils", perm: "menu", group: "Restaurant" },
  { to: ADMIN + "/team", label: "Staff", icon: "users", perm: "staff", group: "People" },
  { to: OPS.payroll, label: "Payroll", icon: "wallet", perm: "payroll", group: "People" },
  { to: ADMIN + "/biometric", label: "Biometric", icon: "finger", perm: "biometric", group: "People" },
  { to: OPS.settings, label: "Settings", icon: "gear", perm: "settings", group: "System" },
  { to: ADMIN + "/activity", label: "Activity log", icon: "pulse", perm: "activity", group: "System" },
  { to: ADMIN + "/account", label: "Account", icon: "user", perm: "account", group: "System" },
];

const GROUPS = ["Overview", "Daily work", "Hotel", "Restaurant", "People", "System"];

const TYPE_LABEL: Record<string, string> = { owner: "Admin", manager: "Manager", reception: "Reception", waiter: "Waiter", kitchen: "Kitchen", store: "Store keeper" };

const ICONS: Record<string, string> = {
  home: "M3 11l9-8 9 8v10a1 1 0 0 1-1 1h-5v-7h-6v7H4a1 1 0 0 1-1-1z",
  calendar: "M4 6h16v14H4z M4 10h16 M8 3v4 M16 3v4",
  chart: "M4 20V10 M10 20V4 M16 20v-7 M2 20h20",
  bed: "M3 19V6 M3 15h18v4 M21 15v-3a3 3 0 0 0-3-3h-7v6",
  tag: "M3 12V4h8l9 9-8 8z M7.5 7.5h.01",
  image: "M4 5h16v14H4z M4 16l5-5 4 4 3-3 4 4 M9 9h.01",
  utensils: "M6 3v8 M10 3v8 M6 7h4 M8 11v10 M17 3c-2 2-3 5-3 8h3v10",
  ban: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18 M5.6 5.6l12.8 12.8",
  flame: "M12 2c1 4 5 5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 0 2 1 3 2 3 0-3-1-5 1-9z",
  box: "M21 8l-9-5-9 5v8l9 5 9-5z M3 8l9 5 9-5 M12 13v8",
  users: "M16 20v-1a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v1 M9.5 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7 M21 20v-1a4 4 0 0 0-3-3.9 M16 4.1a3.5 3.5 0 0 1 0 6.8",
  wallet: "M3 7h16a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M3 7l12-4v4 M17 14h.01",
  finger: "M12 11v4 M8 15c0-3 1-5 4-5s4 2 4 5 M5 17c0-5 2-9 7-9s7 4 7 9 M9 21c1-2 1-3 1-5",
  gear: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6 M12 2v3 M12 19v3 M2 12h3 M19 12h3 M4.9 4.9l2.1 2.1 M17 17l2.1 2.1 M4.9 19.1L7 17 M17 7l2.1-2.1",
  pulse: "M3 12h4l3-8 4 16 3-8h4",
  user: "M20 21v-1a5 5 0 0 0-5-5H9a5 5 0 0 0-5 5v1 M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8",
};

function NavIcon({ name }: { name: string }) {
  return (
    <svg className="nav-ico" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={ICONS[name]} />
    </svg>
  );
}

/** Number of bills waiting for the admin to approve their cancellation. */
function useCancelsWaiting(): number {
  const { admin } = useAuth();
  const live = useLiveStatus();
  const { data } = useQuery({
    queryKey: ["admin", "bill-cancels", "waiting"],
    queryFn: () => api<{ count: number }>("/api/admin/pos/bill-cancels/waiting"),
    enabled: can(admin, CANCELS),
    refetchInterval: live ? 120_000 : 30_000,
  });
  return data?.count ?? 0;
}

function Shell() {
  const { admin, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const home = homePath(admin);
  const tagline = TYPE_LABEL[admin?.user_type ?? "owner"] ?? "Staff";

  useEffect(() => setOpen(false), [location.pathname]);

  // Number of website bookings waiting to be confirmed, shown next to "Bookings" (or "Front desk" for people without Bookings).
  const alerts = useBookingAlerts();
  const waiting = alerts.data?.pending ?? 0;
  const badgeOn = can(admin, "bookings") ? "Bookings" : "Front desk";

  const cancels = useCancelsWaiting();

  // Live updates: a new website booking pops up at once, and every page fetches again the data that just changed
  // (only what is on screen is fetched at once; the rest is fetched when it is next opened).
  const queryClient = useQueryClient();
  const live = useLiveConnection(!!admin);
  useLive((msg) => {
    if (msg.type === "booking.new") queryClient.invalidateQueries({ queryKey: ["admin", "booking-alerts"] });
    if (msg.type === "changed") {
      queryClient.invalidateQueries({ predicate: (q) => q.queryKey[0] === "admin" && queryIsStale(msg, String(q.queryKey[1])) });
    }
  });

  return (
    <div className="admin">
      <div className="admin-top">
        <Link to={home} className="brand">
          <Logo size={46} />
          <span className="brand-name">
            ForthPOS Demo Hotel
            <span className="tagline">{tagline}</span>
          </span>
        </Link>
        <button type="button" className="btn btn-ghost btn-sm" aria-expanded={open} aria-controls="admin-side" onClick={() => setOpen((o) => !o)}>
          {open ? "Close" : "Menu"}
        </button>
      </div>

      <aside id="admin-side" className={`admin-side ${open ? "open" : ""}`}>
        <Link to={home} className="brand">
          <Logo size={54} />
          <span className="brand-name">
            ForthPOS Demo Hotel
            <span className="tagline">{tagline}</span>
          </span>
        </Link>
        <nav className="admin-nav" aria-label={tagline}>
          {GROUPS.map((group) => {
            const items = NAV.filter((i) => i.group === group && can(admin, i.perm) && (!i.who || i.who === admin?.role));
            if (!items.length) return null;
            return (
              <div className="nav-group" key={group}>
                <span className="nav-title">{group}</span>
                {items.map((item) => (
                  <NavLink key={item.label + item.to} to={item.to} end={item.end}>
                    <NavIcon name={item.icon} />
                    <span className="nav-label">{item.label}</span>
                    {item.label === badgeOn && !!waiting && canSeeBookingAlerts(admin) && (
                      <span className="count" aria-label={`${waiting} waiting for approval`}>
                        {waiting}
                      </span>
                    )}
                    {item.to === OPS.cancels && cancels > 0 && (
                      <span className="count" aria-label={`${cancels} waiting for approval`}>
                        {cancels}
                      </span>
                    )}
                  </NavLink>
                ))}
              </div>
            );
          })}
        </nav>
        <div className="bottom">
          <span className="who">Logged in as {admin?.full_name || admin?.email}</span>
          <span className={`live-state ${live ? "on" : ""}`} title={live ? "New bookings and changes appear here as they happen." : "Reconnecting… The page still updates every few seconds."}>
            <span className="dot" aria-hidden="true" /> {live ? "Live updates on" : "Reconnecting…"}
          </span>
          <a className="btn btn-ghost btn-sm" href="/" target="_blank" rel="noreferrer">
            View website
          </a>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={async () => {
              const back = loginPath();
              await logout();
              navigate(back, { replace: true });
            }}
          >
            Log out
          </button>
        </div>
      </aside>

      <BookingAlerts />

      <main className="admin-main" id="main">
        <div className="inner">
          {can(admin, "cancelbills") && cancels > 0 && location.pathname !== OPS.cancels && (
            <div className="cancel-bar" role="status">
              <span>{cancels === 1 ? "1 bill is waiting" : `${cancels} bills are waiting`} for your approval to be cancelled.</span>
              <Link className="btn btn-primary btn-sm" to={OPS.cancels}>
                Review
              </Link>
            </div>
          )}
          <Outlet />
          <PoweredBy />
        </div>
      </main>
    </div>
  );
}

export default function AdminLayout() {
  return (
    <RequireAdmin>
      <Shell />
    </RequireAdmin>
  );
}
