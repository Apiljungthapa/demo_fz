import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { ChartCard, ColumnChart, RankedBars } from "../../components/admin/Charts";
import { Empty, ErrorNote, Loading, StatusBadge } from "../../components/ui";
import { api } from "../../lib/api";
import { formatCompactRange, formatDate, formatShortDateTime } from "../../lib/dates";
import { compactMoney, count, money, plural } from "../../lib/format";
import { useTitle } from "../../lib/hooks";
import type { AdminBooking, Charts, Summary } from "../../lib/types";
import { ADMIN } from "../../config/admin";
import { OPS } from "../../ops/paths";

function Delta({ now, before, money: isMoney }: { now: number; before: number; money?: boolean }) {
  if (before === 0 && now === 0) return <span className="delta">Same as last month</span>;
  const diff = now - before;
  const text = isMoney ? compactMoney(Math.abs(diff)) : count(Math.abs(diff));
  if (diff === 0) return <span className="delta">Same as last month</span>;
  return (
    <span className={`delta ${diff > 0 ? "up" : "down"}`}>
      {diff > 0 ? "▲" : "▼"} {text} {diff > 0 ? "more" : isMoney ? "less" : "fewer"} than last month
    </span>
  );
}

type BizToday = {
  today: { restaurant: number; rooms: number; total: number };
  yesterday: { total: number };
  rooms: { occupied: number; total: number; occupancy_pct: number; guests_in_house: number };
  open_orders: { count: number; amount: number };
  low_stock_count: number;
};

/** Money taken today at the restaurant and front desk, from the same live figures the staff see. */
function BusinessToday() {
  const biz = useQuery({ queryKey: ["admin", "biz-today"], queryFn: () => api<BizToday>("/api/admin/pos/dashboard"), refetchInterval: 30_000 });
  if (!biz.data) return null;
  const d = biz.data;
  return (
    <section className="biz-strip" aria-label="Business today">
      <div className="biz-main">
        <span className="label">Sales today</span>
        <span className="value">{money(d.today.total)}</span>
        <span className="delta">
          Restaurant {money(d.today.restaurant)} · Rooms {money(d.today.rooms)}
        </span>
      </div>
      <Link className="biz-item" to={OPS.reports}>
        <span className="label">Rooms occupied</span>
        <span className="value">
          {d.rooms.occupied}/{d.rooms.total}
        </span>
        <span className="delta">{d.rooms.guests_in_house} guests in house</span>
      </Link>
      <Link className="biz-item" to={OPS.reports}>
        <span className="label">Open restaurant bills</span>
        <span className="value">{d.open_orders.count}</span>
        <span className="delta">{money(d.open_orders.amount)} not yet paid</span>
      </Link>
      <Link className="biz-item" to={OPS.reports}>
        <span className="label">Low stock items</span>
        <span className="value">{d.low_stock_count}</span>
        <span className="delta">{d.low_stock_count ? "Staff should reorder" : "All stocked"}</span>
      </Link>
    </section>
  );
}

function BookingList({ items, empty, showCreated }: { items: AdminBooking[]; empty: string; showCreated?: boolean }) {
  const navigate = useNavigate();
  if (items.length === 0) return <p className="muted" style={{ padding: "0 24px 24px" }}>{empty}</p>;
  return (
    <div className="table-wrap">
      <table className="table table-stack">
        <thead>
          <tr>
            <th scope="col">Guest</th>
            <th scope="col">{showCreated ? "Booked" : "Stay"}</th>
            <th scope="col">Status</th>
          </tr>
        </thead>
        <tbody>
          {items.map((b) => (
            <tr key={b.id} className="clickable" onClick={() => navigate(`${ADMIN}/bookings/${b.id}`)}>
              <td data-label="Guest">
                <Link to={`${ADMIN}/bookings/${b.id}`} onClick={(e) => e.stopPropagation()} className="strong">
                  {b.first_name} {b.last_name}
                </Link>
                <div className="muted small">{b.room.name}</div>
              </td>
              {showCreated ? (
                <td data-label="Booked" className="nowrap">
                  {formatShortDateTime(b.created_at)}
                  <div className="muted small">for {formatCompactRange(b.check_in, b.check_out)}</div>
                </td>
              ) : (
                <td data-label="Stay" className="nowrap">
                  {formatCompactRange(b.check_in, b.check_out)}
                  <div className="muted small">{plural(b.nights, "night")}</div>
                </td>
              )}
              <td data-label="Status">
                <StatusBadge status={b.status} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function DashboardPage() {
  useTitle("Dashboard");
  const [range, setRange] = useState<"30d" | "12m">("30d");

  const summary = useQuery({
    queryKey: ["admin", "summary"],
    queryFn: () => api<Summary>("/api/admin/dashboard/summary"),
    refetchInterval: 60_000,
  });
  const charts = useQuery({
    queryKey: ["admin", "charts", range],
    queryFn: () => api<Charts>("/api/admin/dashboard/charts", { query: { range } }),
    placeholderData: keepPreviousData,
  });

  if (summary.isPending) return <Loading label="Loading dashboard…" />;
  if (summary.isError) return <ErrorNote message="We could not load the dashboard." onRetry={() => summary.refetch()} />;
  const s = summary.data;
  const c = charts.data;
  const period = range === "30d" ? "Last 30 days" : "Last 12 months";
  const sum = (points: { value: number }[]) => points.reduce((t, p) => t + p.value, 0);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Dashboard</h1>
          <p>{formatDate(s.today)}</p>
        </div>
        <Link to={ADMIN + "/bookings"} className="btn btn-dark">
          View all bookings
        </Link>
      </div>

      <BusinessToday />

      <div className="stats">
        <Link className="stat" to={`${ADMIN}/bookings?date_field=check_in&date_from=${s.today}&date_to=${s.today}`}>
          <span className="label">Arriving today</span>
          <span className="value">{count(s.arrivals_today)}</span>
        </Link>
        <div className="stat">
          <span className="label">Leaving today</span>
          <span className="value">{count(s.departures_today)}</span>
        </div>
        <Link className="stat" to={ADMIN + "/bookings?status=checked_in"}>
          <span className="label">Staying now</span>
          <span className="value">{count(s.in_house)}</span>
        </Link>
        <Link className="stat" to={ADMIN + "/bookings?status=pending"}>
          <span className="label">Waiting for staff to confirm</span>
          <span className="value">{count(s.pending)}</span>
        </Link>
        <div className="stat">
          <span className="label">Bookings this month</span>
          <span className="value">{count(s.bookings_this_month)}</span>
          <Delta now={s.bookings_this_month} before={s.bookings_last_month} />
        </div>
        <div className="stat">
          <span className="label">Revenue this month</span>
          <span className="value">{compactMoney(s.revenue_this_month)}</span>
          <Delta now={s.revenue_this_month} before={s.revenue_last_month} money />
        </div>
        <div className="stat">
          <span className="label">Rooms booked, next 30 days</span>
          <span className="value">{s.occupancy_next_30}%</span>
          <span className="delta">of {count(s.rooms_total)} rooms on sale</span>
        </div>
      </div>

      <div className="panel-head" style={{ marginTop: 8 }}>
        <h2 className="h4" style={{ fontFamily: "var(--font-body)", fontWeight: 700 }}>
          Trends
        </h2>
        <div className="segmented" role="group" aria-label="Time range">
          <button type="button" aria-pressed={range === "30d"} onClick={() => setRange("30d")}>
            Last 30 days
          </button>
          <button type="button" aria-pressed={range === "12m"} onClick={() => setRange("12m")}>
            Last 12 months
          </button>
        </div>
      </div>

      {charts.isError && <ErrorNote message="We could not load the charts." onRetry={() => charts.refetch()} />}
      {charts.isPending && <Loading label="Loading charts…" />}
      {c && (
        <div className="grid-2" style={{ opacity: charts.isFetching ? 0.6 : 1 }}>
          <ChartCard
            title="Bookings made"
            subtitle={`${period}, not counting cancelled`}
            figure={count(sum(c.bookings_over_time))}
            data={c.bookings_over_time}
            format={count}
            valueLabel="Bookings"
          >
            <ColumnChart data={c.bookings_over_time} format={(v) => `${count(v)} bookings`} tickFormat={count} label={`Bookings made, ${period}`} />
          </ChartCard>
          <ChartCard
            title="Revenue"
            subtitle={`${period}, confirmed stays by check-in date`}
            figure={compactMoney(sum(c.revenue_over_time))}
            data={c.revenue_over_time}
            format={money}
            valueLabel="Revenue"
          >
            <ColumnChart data={c.revenue_over_time} format={money} tickFormat={(v) => compactMoney(v).replace(/^\S+ /, "")} label={`Revenue, ${period}`} />
          </ChartCard>
          <ChartCard title="Bookings by room" subtitle={period} data={c.by_room} format={count} valueLabel="Bookings">
            {c.by_room.length ? (
              <RankedBars data={c.by_room} format={count} label={`Bookings by room, ${period}`} />
            ) : (
              <Empty title="No rooms yet" />
            )}
          </ChartCard>
          <ChartCard title="Bookings by status" subtitle={`Bookings made in the ${period.toLowerCase()}`} data={c.by_status} format={count} valueLabel="Bookings">
            <RankedBars data={c.by_status} format={count} label={`Bookings by status, ${period}`} />
          </ChartCard>
          <div style={{ gridColumn: "1 / -1" }}>
            <ChartCard
              title="Rooms booked, next 30 days"
              subtitle="Share of rooms taken each night, including pending bookings"
              data={c.occupancy_next_30}
              format={(v) => `${v}%`}
              valueLabel="Booked"
            >
              <ColumnChart
                data={c.occupancy_next_30}
                format={(v) => `${v}% of rooms booked`}
                tickFormat={(v) => `${v}%`}
                maxValue={100}
                height={220}
                label="Share of rooms booked each night for the next 30 days"
              />
            </ChartCard>
          </div>
        </div>
      )}

      <div className="grid-2" style={{ marginTop: 24 }}>
        <section className="panel panel-flush">
          <div className="panel-head">
            <div>
              <h2>Arriving in the next 7 days</h2>
            </div>
            <Link to={ADMIN + "/bookings?date_field=check_in&sort=check_in&order=asc"} className="small strong">
              All arrivals
            </Link>
          </div>
          <BookingList items={s.upcoming_arrivals} empty="No arrivals in the next 7 days." />
        </section>
        <section className="panel panel-flush">
          <div className="panel-head">
            <div>
              <h2>Latest bookings</h2>
            </div>
            <Link to={ADMIN + "/bookings"} className="small strong">
              All bookings
            </Link>
          </div>
          <BookingList items={s.recent_bookings} empty="No bookings yet." showCreated />
        </section>
      </div>
    </>
  );
}
