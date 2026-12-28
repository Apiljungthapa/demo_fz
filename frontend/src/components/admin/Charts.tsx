/* Dashboard charts. One series each, drawn in the brand red: thin bars with rounded
   data ends, a hairline grid, a tooltip on hover and a table view for every chart. */

import { useId, useState, type ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Point } from "../../lib/types";

const BAR = "#1d4ed8";
const GRID = "#e5eaf2";
const AXIS_TEXT = "#57534e";
const HOVER = "#eff6ff";

const tick = { fill: AXIS_TEXT, fontSize: 12, fontFamily: "Mulish, sans-serif" };

interface CardProps {
  title: string;
  subtitle?: string;
  figure?: ReactNode;
  data: Point[];
  format: (v: number) => string;
  valueLabel: string;
  children: ReactNode;
}

export function ChartCard({ title, subtitle, figure, data, format, valueLabel, children }: CardProps) {
  const [table, setTable] = useState(false);
  const tableId = useId();
  return (
    <section className="chart-card">
      <div className="head">
        <div>
          <h2>{title}</h2>
          {subtitle && <p className="sub">{subtitle}</p>}
          {figure && <p className="figure">{figure}</p>}
        </div>
        <button type="button" className="btn btn-outline btn-sm" aria-expanded={table} aria-controls={tableId} onClick={() => setTable((t) => !t)}>
          {table ? "Show chart" : "Show table"}
        </button>
      </div>
      {table ? (
        <div className="chart-table" id={tableId}>
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Period</th>
                <th scope="col" className="right">
                  {valueLabel}
                </th>
              </tr>
            </thead>
            <tbody>
              {data.map((d) => (
                <tr key={d.key}>
                  <td>{d.label}</td>
                  <td className="right num">{format(d.value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div id={tableId}>{children}</div>
      )}
    </section>
  );
}

function TooltipBox({ active, payload, format }: { active?: boolean; payload?: { payload: Point }[]; format: (v: number) => string }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <div className="chart-tooltip">
      <div className="t">{p.label}</div>
      <div className="num">{format(p.value)}</div>
    </div>
  );
}

/** Vertical bars over time (days or months). */
export function ColumnChart({
  data,
  format,
  tickFormat,
  height = 240,
  maxValue,
  label,
}: {
  data: Point[];
  format: (v: number) => string;
  tickFormat: (v: number) => string;
  height?: number;
  maxValue?: number;
  label: string;
}) {
  const many = data.length > 14;
  return (
    <div role="img" aria-label={label}>
      <ResponsiveContainer width="100%" height={height}>
        <BarChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }} barCategoryGap={many ? "18%" : "30%"}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis
            dataKey="label"
            tick={tick}
            tickLine={false}
            axisLine={{ stroke: "#cbd3df" }}
            interval="preserveStartEnd"
            minTickGap={many ? 18 : 6}
            tickFormatter={(v: string) => (data.length === 12 ? v.slice(0, 3) : v)}
          />
          <YAxis
            tick={tick}
            tickLine={false}
            axisLine={false}
            allowDecimals={false}
            width={56}
            tickFormatter={tickFormat}
            domain={maxValue ? [0, maxValue] : [0, "auto"]}
          />
          <Tooltip cursor={{ fill: HOVER }} content={<TooltipBox format={format} />} isAnimationActive={false} />
          <Bar dataKey="value" fill={BAR} maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Ranked horizontal bars, one per room or status, with the value at the end of each bar. */
export function RankedBars({ data, format, label }: { data: Point[]; format: (v: number) => string; label: string }) {
  const height = Math.max(140, data.length * 40 + 24);
  const longest = Math.max(...data.map((d) => d.label.length), 6);
  return (
    <div role="img" aria-label={label}>
      <ResponsiveContainer width="100%" height={height}>
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 48, left: 0, bottom: 4 }} barCategoryGap="28%">
          <CartesianGrid horizontal={false} stroke={GRID} />
          <XAxis type="number" hide allowDecimals={false} domain={[0, (max: number) => Math.max(1, max)]} />
          <YAxis
            type="category"
            dataKey="label"
            tick={tick}
            tickLine={false}
            axisLine={{ stroke: "#cbd3df" }}
            width={Math.min(170, longest * 7.5 + 16)}
          />
          <Tooltip cursor={{ fill: HOVER }} content={<TooltipBox format={format} />} isAnimationActive={false} />
          <Bar dataKey="value" fill={BAR} maxBarSize={24} radius={[0, 4, 4, 0]} isAnimationActive={false} minPointSize={2}>
            <LabelList dataKey="value" position="right" formatter={(v: unknown) => format(Number(v))} style={{ ...tick, fill: "#000", fontWeight: 700 }} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
