// One test over time (WIREFRAMES §3, FR-DSH-4). The shaded band is the reference range that applied
// to each result, so a later change of range never redraws older results (D-002); critical limits
// are lines, and each result's marker carries its status as a shape as well as a colour. The
// tooltip adds detail only: every value is also in the table beneath, so nothing depends on hovering.

import type { ReactElement } from "react";
import { Area, CartesianGrid, ComposedChart, Line, Tooltip, XAxis, YAxis } from "recharts";

import type { Flag, Result, Series } from "../api/types";
import { formatDate, formatCollected, formatValue, LAB_TIME_ZONE, resultLook, shownValue, usedRangeText } from "../lib/format";
import { StatusTag } from "./StatusTag";
import Chevron, { SUMMARY } from "./Chevron";

const DAY = 86_400_000;

interface Point {
  t: number;
  value: number | null; // null on the two edge points that carry the band to the chart's sides
  band: [number, number] | null;
  criticalLow: number | null;
  criticalHigh: number | null;
  result?: Result;
  flags: Flag[];
}

const num = (text: string | null | undefined) => (text === null || text === undefined ? null : Number(text));

/** A result's limits on the chart's axis, in the canonical unit. A result compared as printed (a
 * lipid in mg/dL) was compared with the printed-unit limits, so those are converted the way its
 * value was, and rounded to the value's places as it was: 150 mg/dL is drawn at 1.69, where that
 * result is, not at 1.6935 above it. The band then sits where the status says (D-075; R32-01). */
function chartLimits(result: Result) {
  const used = result.range_used;
  const printed = used?.as_printed;
  const { multiplier, offset } = result.conversion;
  const places = result.value.split(".")[1]?.length ?? 0;
  const at = (limit: string | null | undefined) => printed
    ? (limit == null ? null : Number((Number(limit) * Number(multiplier) + Number(offset)).toFixed(places)))
    : num(limit);
  const from = printed ?? used;
  return { low: at(from?.low), high: at(from?.high), criticalLow: at(from?.critical_low), criticalHigh: at(from?.critical_high) };
}

/** A round step for about five gridlines: 1, 2, 2.5 or 5 times a power of ten. */
function niceStep(raw: number): number {
  const power = 10 ** Math.floor(Math.log10(raw));
  return ([1, 2, 2.5, 5, 10].find((f) => f * power >= raw) ?? 10) * power;
}

export interface ChartData {
  points: Point[];
  yDomain: [number, number];
  yTicks: number[];
  xDomain: [number, number];
  xTicks: number[];
  /** Whether the time ticks are month starts or, for a short span, days. */
  xUnit: "month" | "day";
  /** Critical limits too far from the results to draw without squashing them, named in the caption instead. */
  offChart: { below: number[]; above: number[] };
}

/** The chart's points and axes, from the series the API sent. The value axis covers the results
 * and their reference ranges; a critical limit is drawn when it lies within one span of them, so
 * urea's critical limit near 36 mmol/L doesn't flatten results between 2 and 8 (D-062). */
export function chartData(series: Series): ChartData {
  const real = series.points.map(({ result, flags }) => ({
    t: Date.parse(result.collected_at), value: Number(result.value), result, flags, ...chartLimits(result),
  }));

  const finite = (ns: (number | null)[]) => ns.filter((n): n is number => n !== null && Number.isFinite(n));
  const core = finite(real.flatMap((p) => [p.value, p.low, p.high]));
  const coreLo = Math.min(...core);
  const coreHi = Math.max(...core);
  const reach = coreHi - coreLo || Math.abs(coreHi) * 0.5 || 1;
  const shown = (n: number | null) => n !== null && n >= coreLo - reach && n <= coreHi + reach;
  const limits = finite(real.flatMap((p) => [p.criticalLow, p.criticalHigh]));
  const offChart = {
    below: [...new Set(limits.filter((n) => n < coreLo - reach))].sort((x, y) => x - y),
    above: [...new Set(limits.filter((n) => n > coreHi + reach))].sort((x, y) => x - y),
  };

  const known = [...core, ...limits.filter(shown)];
  const lo = Math.min(...known);
  const hi = Math.max(...known);
  const step = niceStep(((hi - lo) || Math.abs(hi) || 1) / 5);
  // a little air above and below, then out to the next round number
  const y0 = Math.floor((lo - step * 0.25) / step) * step;
  const yDomain: [number, number] = [lo >= 0 ? Math.max(0, y0) : y0, Math.ceil((hi + step * 0.25) / step) * step];
  const yTicks: number[] = [];
  for (let v = yDomain[0]; v <= yDomain[1] + step / 2; v += step) yTicks.push(Number(v.toPrecision(10)));

  const first = real[0]!.t;
  const last = real.at(-1)!.t;
  // at least two days each side, so results on one day still get a readable time axis
  const padX = last === first ? 15 * DAY : Math.max((last - first) * 0.04, 2 * DAY);
  const xDomain: [number, number] = [first - padX, last + padX];

  const points: Point[] = real.map((p) => ({
    t: p.t, value: p.value, result: p.result, flags: p.flags,
    criticalLow: shown(p.criticalLow) ? p.criticalLow : null,
    criticalHigh: shown(p.criticalHigh) ? p.criticalHigh : null,
    // a range with one limit only (a cut-off) is shaded to the chart's edge on the open side
    band: p.low === null && p.high === null ? null : [p.low ?? yDomain[0], p.high ?? yDomain[1]],
  }));
  const edge = (t: number, from: Point): Point => ({ ...from, t, value: null, result: undefined, flags: [] });
  return {
    points: [edge(xDomain[0], points[0]!), ...points, edge(xDomain[1], points.at(-1)!)],
    yDomain, yTicks, xDomain, ...timeTicks(xDomain), offChart,
  };
}

const LAB_OFFSET = 3_600_000; // Lagos keeps UTC+1 all year, with no daylight saving

/** Ticks on the first of a month, evenly spaced, at most six: every 1, 2, 3, 6, 12 or 24 months. */
function monthTicks([from, to]: [number, number]): number[] {
  const months = (to - from) / (30.44 * DAY);
  const step = [1, 2, 3, 6, 12, 24].find((n) => months / n <= 6) ?? 24;
  const start = new Date(from + LAB_OFFSET);
  let year = start.getUTCFullYear();
  let month = Math.ceil((start.getUTCMonth() + (start.getUTCDate() > 1 ? 1 : 0)) / step) * step;
  const ticks: number[] = [];
  for (;;) {
    const t = Date.UTC(year + Math.floor(month / 12), month % 12, 1) - LAB_OFFSET;
    if (t > to) break;
    if (t >= from) ticks.push(t);
    month += step;
  }
  return ticks;
}

/** Month starts when at least two are in view; otherwise midnights every 1, 2, 5, 7 or 14 days, so
 * results within one month never leave the time axis blank (R24-01). */
function timeTicks(domain: [number, number]): { xTicks: number[]; xUnit: "month" | "day" } {
  const months = monthTicks(domain);
  if (months.length >= 2) return { xTicks: months, xUnit: "month" };
  const [from, to] = domain;
  const step = [1, 2, 5, 7, 14].find((n) => (to - from) / DAY / n <= 6) ?? 14;
  const ticks: number[] = [];
  for (let t = Math.ceil((from + LAB_OFFSET) / DAY) * DAY - LAB_OFFSET; t <= to; t += step * DAY) ticks.push(t);
  return { xTicks: ticks, xUnit: "day" };
}

const dayMonth = new Intl.DateTimeFormat("en-GB", { timeZone: LAB_TIME_ZONE, day: "numeric", month: "short" });
const monthYear = new Intl.DateTimeFormat("en-GB", { timeZone: LAB_TIME_ZONE, month: "short", year: "numeric" });

export function TrendChart({ series }: { series: Series }) {
  // A coded test (D-145) reports findings, not numbers: a line through the answers' ranks would
  // mean nothing, so its results are listed instead.
  if (series.points.every(({ result }) => result.answer != null)) {
    return (
      <div>
        <p className="text-sm text-muted">This test reports a finding, not a number, so its results are listed, oldest first.</p>
        <SeriesTable series={series} />
      </div>
    );
  }
  const { points, yDomain, yTicks, xDomain, xTicks, xUnit, offChart } = chartData(series);
  const tickDate = xUnit === "month" ? monthYear : dayMonth;
  const unit = series.biomarker.canonical_unit;
  const real = series.points;
  const offChartText = [offChart.below.length && `below ${offChart.below.join(" or ")}`,
                        offChart.above.length && `above ${offChart.above.join(" or ")}`].filter(Boolean).join(", ");
  const hasCritical = points.some((p) => p.criticalLow !== null || p.criticalHigh !== null);
  const description = `${series.biomarker.name} in ${unit}: ${real.length} ${real.length === 1 ? "result" : "results"} from `
    + `${formatDate(real[0]!.result.collected_at)} to ${formatDate(real.at(-1)!.result.collected_at)}. `
    + "The shaded band is the reference range that applied to each result. The values are in the table below.";

  return (
    <figure>
      <ComposedChart data={points} responsive style={{ width: "100%", height: 320 }} desc={description}
                     margin={{ top: 12, right: 16, bottom: 4, left: 0 }}>
        <CartesianGrid vertical={false} stroke="var(--color-rule)" />
        <XAxis dataKey="t" type="number" scale="time" domain={xDomain} ticks={xTicks} tickFormatter={(t: number) => tickDate.format(t)}
               tick={{ fill: "var(--color-muted)", fontSize: 12 }} stroke="var(--color-edge)" tickLine={false} minTickGap={24} />
        <YAxis domain={yDomain} ticks={yTicks} allowDataOverflow tick={{ fill: "var(--color-muted)", fontSize: 12 }} stroke="var(--color-edge)" tickLine={false}
               width={48} allowDecimals tickFormatter={(n: number) => String(Number(n.toPrecision(4)))} />
        <Area dataKey="band" type="step" stroke="none" fill="var(--color-band)" fillOpacity={0.6}
              isAnimationActive={false} activeDot={false} connectNulls={false} />
        {hasCritical && (
          <>
            <Line dataKey="criticalLow" type="step" stroke="var(--color-critical)" strokeWidth={1.5} strokeDasharray="5 4"
                  dot={false} activeDot={false} isAnimationActive={false} />
            <Line dataKey="criticalHigh" type="step" stroke="var(--color-critical)" strokeWidth={1.5} strokeDasharray="5 4"
                  dot={false} activeDot={false} isAnimationActive={false} />
          </>
        )}
        <Line dataKey="value" type="linear" stroke="var(--color-ink)" strokeWidth={2} connectNulls
              dot={Marker} activeDot={false} isAnimationActive={false} />
        <Tooltip content={PointTooltip} cursor={{ stroke: "var(--color-edge)", strokeWidth: 1 }} isAnimationActive={false} />
      </ComposedChart>
      <figcaption className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted">
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden="true" className="inline-block h-3 w-5 rounded-[2px] bg-band" /> Reference range
        </span>
        {hasCritical && (
          <span className="inline-flex items-center gap-1.5">
            <svg width="20" height="4" aria-hidden="true"><line x1="0" y1="2" x2="20" y2="2" stroke="var(--color-critical)" strokeWidth="1.5" strokeDasharray="5 4" /></svg>
            Critical limit
          </span>
        )}
        <span>▲ high · ▼ low · doubled when critical · hollow: the lab gave only a bound</span>
        {offChartText && <span className="text-ink">Critical limits {offChartText} {unit} are off the chart.</span>}
      </figcaption>
      <details className="mt-3">
        <summary className={`${SUMMARY} font-semibold text-methylene-deep`}><Chevron />Show the values as a table</summary>
        <SeriesTable series={series} />
      </details>
    </figure>
  );
}

function SeriesTable({ series }: { series: Series }) {
  return (
    <div className="mt-2 overflow-x-auto">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">{series.biomarker.name} results, oldest first</caption>
        <thead className="border-b border-rule text-muted">
          <tr>
            <th scope="col" className="py-2 pr-4 font-semibold">Collected</th>
            <th scope="col" className="py-2 pr-4 font-semibold">Result</th>
            <th scope="col" className="py-2 pr-4 font-semibold">Status</th>
            <th scope="col" className="py-2 pr-4 font-semibold">Range used</th>
            <th scope="col" className="py-2 font-semibold">From the file</th>
          </tr>
        </thead>
        <tbody className="tabular">
          {series.points.map(({ result }) => (
            <tr key={result.id} className="border-b border-rule last:border-b-0">
              <th scope="row" className="py-2 pr-4 font-normal">
                <time dateTime={result.collected_at}>{formatCollected(result.collected_at)}</time>
              </th>
              <td className="py-2 pr-4 font-semibold">{shownValue(result).text} {shownValue(result).unit}</td>
              <td className="py-2 pr-4"><StatusTag look={resultLook(result)} /></td>
              <td className="py-2 pr-4">{result.answer != null ? "–" : usedRangeText(result.range_used)}</td>
              <td className="py-2 text-muted">{result.raw_value} {result.raw_unit}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const TONE_FILL = {
  critical: "var(--color-critical)",
  abnormal: "var(--color-abnormal)",
  normal: "var(--color-ink)",
  info: "var(--color-ink)",
  none: "var(--color-none)",
} as const;

/** A result's marker: a circle when in range, a triangle pointing the way it is out, two for a
 * critical value; hollow for a censored value such as "<5", and grey with no range to compare. */
function Marker(props: { cx?: number; cy?: number; index?: number; payload?: Point }): ReactElement {
  const { cx, cy, index, payload } = props;
  if (cx === undefined || cy === undefined || !payload?.result) return <g key={`m-${index}`} />;
  const result = payload.result;
  const look = resultLook(result);
  const colour = TONE_FILL[look.tone];
  const hollow = result.comparator !== "=" || result.range_status === "no_range";
  const fill = hollow ? "var(--color-paper)" : colour;
  const up = result.range_status === "high" || result.range_status === "critical_high";
  const down = result.range_status === "low" || result.range_status === "critical_low";
  const critical = look.tone === "critical";
  const triangle = (dy: number) => up ? `M${cx - 6} ${cy + 4 + dy} L${cx + 6} ${cy + 4 + dy} L${cx} ${cy - 6 + dy} Z`
    : `M${cx - 6} ${cy - 4 + dy} L${cx + 6} ${cy - 4 + dy} L${cx} ${cy + 6 + dy} Z`;
  // the paper ring keeps each marker clear of the line and the band behind it
  const ring = { stroke: "var(--color-paper)", strokeWidth: 2, paintOrder: "stroke" as const };
  return (
    <g key={`m-${index}`}>
      {up || down ? (
        <>
          <path d={triangle(0)} fill={fill} {...ring} />
          <path d={triangle(0)} fill="none" stroke={colour} strokeWidth={1.5} />
          {critical && (
            <>
              <path d={triangle(up ? -9 : 9)} fill={fill} {...ring} />
              <path d={triangle(up ? -9 : 9)} fill="none" stroke={colour} strokeWidth={1.5} />
            </>
          )}
        </>
      ) : (
        <>
          <circle cx={cx} cy={cy} r={5} fill={fill} {...ring} />
          <circle cx={cx} cy={cy} r={4.25} fill="none" stroke={colour} strokeWidth={1.5} />
        </>
      )}
    </g>
  );
}

function PointTooltip({ active, payload }: { active?: boolean; payload?: readonly { payload?: Point }[] }) {
  const point = payload?.[0]?.payload;
  if (!active || !point?.result) return null;
  const result = point.result;
  return (
    <div className="max-w-xs rounded-control border border-edge bg-paper px-3 py-2 text-sm shadow-md">
      <p className="text-muted tabular">{formatCollected(result.collected_at)}</p>
      <p className="mt-0.5">
        <span className="text-lg font-bold tabular">{formatValue(result.value, result.comparator)}</span>{" "}
        <span className="font-semibold text-muted">{result.unit}</span>
      </p>
      <StatusTag look={resultLook(result)} className="mt-1" />
      <p className="mt-1.5 text-muted">From the file: {result.raw_value} {result.raw_unit}</p>
      {point.flags.map((flag) => <p key={flag.id} className="mt-1.5 border-t border-rule pt-1.5">{flag.reason}</p>)}
    </div>
  );
}
