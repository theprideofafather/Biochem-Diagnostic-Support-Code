// Where a value sits against its reference interval: the band it should fall in, the zones
// beyond it, the critical limits, and a marker at the value (D-059). It sits beside the status
// word, never instead of it, and its label says the same in words.

import { useId } from "react";

import type { Comparator } from "../api/types";

export interface Limits {
  low: number | null;
  high: number | null;
  criticalLow: number | null;
  criticalHigh: number | null;
}

const WIDTH = 200;
const HEIGHT = 22;
const TRACK_Y = 7;
const TRACK_H = 10;

function toNumber(text: string | null | undefined): number | null {
  if (text === null || text === undefined || text === "") return null;
  const n = Number(text);
  return Number.isFinite(n) ? n : null;
}

export function limitsFrom(source: {
  low?: string | null; high?: string | null; critical_low?: string | null; critical_high?: string | null;
}): Limits {
  return {
    low: toNumber(source.low), high: toNumber(source.high),
    criticalLow: toNumber(source.critical_low), criticalHigh: toNumber(source.critical_high),
  };
}

export function describeLimits(limits: Limits, unit: string): string {
  const parts: string[] = [];
  if (limits.low !== null && limits.high !== null) parts.push(`reference ${limits.low} to ${limits.high} ${unit}`);
  else if (limits.high !== null) parts.push(`reference up to ${limits.high} ${unit}`);
  else if (limits.low !== null) parts.push(`reference from ${limits.low} ${unit}`);
  if (limits.criticalLow !== null) parts.push(`critical below ${limits.criticalLow}`);
  if (limits.criticalHigh !== null) parts.push(`critical above ${limits.criticalHigh}`);
  return parts.join(", ");
}

interface Props {
  value: string;
  comparator: Comparator;
  unit: string;
  limits: Limits;
}

export function IntervalStrip({ value, comparator, unit, limits }: Props) {
  const hatch = `hatch-${useId().replace(/[^a-zA-Z0-9]/g, "")}`; // one pattern per strip: ids must be unique
  const v = Number(value);
  const known = [limits.criticalLow, limits.low, limits.high, limits.criticalHigh].filter((n): n is number => n !== null);
  if (!known.length || !Number.isFinite(v)) return null;

  const all = [...known, v];
  const min = Math.min(...all);
  const max = Math.max(...all);
  const pad = (max - min || Math.abs(max) || 1) * 0.14;
  const d0 = Math.max(0, min - pad);
  const d1 = max + pad;
  const x = (n: number) => ((n - d0) / (d1 - d0)) * WIDTH;

  const bandFrom = limits.low ?? d0;
  const bandTo = limits.high ?? d1;
  const markerX = Math.min(Math.max(x(v), 1.5), WIDTH - 1.5);
  const label = `${comparator === "=" ? "" : comparator}${value} ${unit}; ${describeLimits(limits, unit)}`;

  return (
    <svg width={WIDTH} height={HEIGHT} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={label}
         className="shrink-0 overflow-visible">
      <title>{label}</title>
      <defs>
        <pattern id={hatch} width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="4" height="4" fill="var(--color-critical-wash)" />
          <line x1="0" y1="0" x2="0" y2="4" stroke="var(--color-critical)" strokeWidth="1.2" opacity="0.55" />
        </pattern>
      </defs>
      {/* the whole span: neutral, so a test with critical limits only (random glucose, D-014)
          doesn't look abnormal between them */}
      <rect className="strip-zone" x="0" y={TRACK_Y} width={WIDTH} height={TRACK_H} rx="3"
            fill="var(--color-none-wash)" stroke="var(--color-rule)" />
      {/* outside the reference interval but short of a critical limit: abnormal */}
      {limits.low !== null && (
        <rect className="strip-zone" x={x(limits.criticalLow ?? d0)} y={TRACK_Y} height={TRACK_H}
              width={Math.max(x(limits.low) - x(limits.criticalLow ?? d0), 0)} fill="var(--color-abnormal-wash)" />
      )}
      {limits.high !== null && (
        <rect className="strip-zone" x={x(limits.high)} y={TRACK_Y} height={TRACK_H}
              width={Math.max(x(limits.criticalHigh ?? d1) - x(limits.high), 0)} fill="var(--color-abnormal-wash)" />
      )}
      {/* beyond the critical limits: hatched, so it reads without colour */}
      {limits.criticalLow !== null && (
        <rect className="strip-zone" x="0" y={TRACK_Y} width={x(limits.criticalLow)} height={TRACK_H} rx="3"
              fill={`url(#${hatch})`} />
      )}
      {limits.criticalHigh !== null && (
        <rect className="strip-zone" x={x(limits.criticalHigh)} y={TRACK_Y} width={WIDTH - x(limits.criticalHigh)}
              height={TRACK_H} rx="3" fill={`url(#${hatch})`} />
      )}
      {/* the reference interval */}
      {(limits.low !== null || limits.high !== null) && (
        <rect className="strip-band" x={x(bandFrom)} y={TRACK_Y} width={Math.max(x(bandTo) - x(bandFrom), 2)}
              height={TRACK_H} fill="var(--color-band)" stroke="var(--color-normal)" strokeWidth="1" />
      )}
      {/* the value; a censored value points the way its true value lies */}
      <g className="strip-marker" transform={`translate(${markerX} 0)`}>
        <line x1="0" y1="3" x2="0" y2={HEIGHT - 1} stroke="var(--color-ink)" strokeWidth="2" />
        <path d="M-4.5 0 L4.5 0 L0 5 Z" fill="var(--color-ink)" />
        {comparator === "<" && <path d="M-3 12 L-9 12 M-6 9 L-9 12 L-6 15" stroke="var(--color-ink)" strokeWidth="1.6" fill="none" />}
        {comparator === ">" && <path d="M3 12 L9 12 M6 9 L9 12 L6 15" stroke="var(--color-ink)" strokeWidth="1.6" fill="none" />}
      </g>
    </svg>
  );
}

/** The range in numbers, for a caption under the strip: "Reference 3.5–5.1 mmol/L". */
export function rangeCaption(limits: Limits, unit: string): string | null {
  if (limits.low !== null && limits.high !== null) return `Reference ${limits.low}–${limits.high} ${unit}`;
  if (limits.high !== null) return `Reference below ${limits.high} ${unit}`;
  if (limits.low !== null) return `Reference above ${limits.low} ${unit}`;
  const critical = [limits.criticalLow !== null && `below ${limits.criticalLow}`,
                    limits.criticalHigh !== null && `above ${limits.criticalHigh}`].filter(Boolean);
  return critical.length ? `No reference range; critical ${critical.join(" or ")} ${unit}` : null;
}
