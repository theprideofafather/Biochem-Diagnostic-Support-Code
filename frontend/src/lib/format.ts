// How values, times and statuses are written on every screen.

import type { Comparator, FlagCategory, Panel, Patient, RangeStatus, RangeUsed, Result, Severity } from "../api/types";

export const LAB_TIME_ZONE = "Africa/Lagos"; // the lab's wall clock (D-040)

const dateTime = new Intl.DateTimeFormat("en-GB", {
  timeZone: LAB_TIME_ZONE, day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
});
const dateOnly = new Intl.DateTimeFormat("en-GB", {
  timeZone: LAB_TIME_ZONE, day: "numeric", month: "short", year: "numeric",
});

export function formatDateTime(iso: string): string {
  return dateTime.format(new Date(iso));
}

export function formatDate(iso: string): string {
  return dateOnly.format(new Date(iso));
}

const labDay = new Intl.DateTimeFormat("en-CA", { timeZone: LAB_TIME_ZONE, year: "numeric", month: "2-digit", day: "2-digit" });

/** The lab's calendar date some months before now, as the API's "from" expects (YYYY-MM-DD). */
export function labDateMonthsAgo(months: number, now = new Date()): string {
  const then = new Date(now);
  then.setMonth(then.getMonth() - months);
  return labDay.format(then);
}

/** The value exactly as stored, with "<" or ">" for a censored result: never re-rounded. */
export function formatValue(value: string, comparator: Comparator = "="): string {
  return comparator === "=" ? value : `${comparator}${value}`;
}

/** The range a result was compared with, as text. Reference limits are inclusive, except a
 * cut-off such as LDL "< 3.0", where the limit itself is already high (D-034). */
export function rangeText(range: Pick<RangeUsed, "low" | "high" | "high_is_cutoff"> | null): string {
  if (!range || (range.low === null && range.high === null)) return "No reference range";
  if (range.low !== null && range.high !== null) return `${range.low}–${range.high}`;
  if (range.high !== null) return `${range.high_is_cutoff ? "<" : "≤"} ${range.high}`;
  return `≥ ${range.low}`;
}

/** The text of the limits a result was actually compared with: in the printed unit when it was
 * compared as printed, as a lipid in mg/dL is (D-075). */
export function usedRangeText(range: RangeUsed | null): string {
  const printed = range?.as_printed;
  return printed ? `${rangeText({ ...printed, high_is_cutoff: range!.high_is_cutoff })} ${printed.unit}` : rangeText(range);
}

export interface StatusLook {
  label: string; // the word, always shown: colour is never the only signal
  symbol: string; // shown beside the word, hidden from screen readers
  tone: "critical" | "abnormal" | "info" | "normal" | "none";
}

export const STATUS: Record<RangeStatus, StatusLook> = {
  critical_high: { label: "Critical high", symbol: "▲▲", tone: "critical" },
  high: { label: "High", symbol: "▲", tone: "abnormal" },
  normal: { label: "Normal", symbol: "", tone: "normal" },
  low: { label: "Low", symbol: "▼", tone: "abnormal" },
  critical_low: { label: "Critical low", symbol: "▼▼", tone: "critical" },
  no_range: { label: "No reference range", symbol: "–", tone: "none" },
};

/** A result's status. A censored value such as "<4.0" is given the most serious status it could
 * have, so a person checks it (D-045); it is then shown as possible, never as a fact. */
export function resultLook(result: Pick<Result, "range_status" | "range_status_certain">): StatusLook {
  const look = STATUS[result.range_status];
  if (result.range_status_certain || result.range_status === "no_range") return look;
  return { ...look, label: `Possibly ${look.label.toLowerCase()}` };
}

/** A flag's look: its category, or for a change or trend what kind it is (WIREFRAMES §2). */
export function flagLook(category: FlagCategory, severity: Severity): StatusLook {
  switch (category) {
    case "significant_change":
      return { label: "Significant change", symbol: "Δ", tone: severity === "abnormal" ? "abnormal" : "info" };
    case "rising":
      return { label: "Rising trend", symbol: "↗", tone: "info" };
    case "falling":
      return { label: "Falling trend", symbol: "↘", tone: "info" };
    default:
      return STATUS[category];
  }
}

export const SEVERITY_HEADING: Record<Severity, string> = {
  critical: "Critical",
  abnormal: "Abnormal",
  info: "For information",
};

export const PANEL_NAME: Record<Panel, string> = {
  liver: "Liver",
  renal: "Renal",
  electrolytes: "Electrolytes",
  lipids: "Lipids",
  glycaemic: "Glycaemic",
};

export const PANELS = Object.keys(PANEL_NAME) as Panel[];

/** "Male · 54 years": what the reports say about the patient, nothing more (anonymised data). */
export function describePatient(patient: Patient): string {
  const parts = [patient.sex === "M" ? "Male" : "Female"];
  parts.push(patient.age_at_last_report === null ? "Adult" : `${patient.age_at_last_report} years`);
  return parts.join(" · ");
}

/** Critical limits as text; both are inclusive (D-034): "≤ 2.5 or ≥ 6.5". */
export function criticalText(range: { critical_low: string | null; critical_high: string | null }): string {
  const parts = [range.critical_low !== null && `≤ ${range.critical_low}`, range.critical_high !== null && `≥ ${range.critical_high}`];
  return parts.filter(Boolean).join(" or ") || "None";
}

/** An age band stored as first year and first year after: "18–130 years" (D-019). */
export function ageBandText(min: number, maxExclusive: number): string {
  return `${min}–${maxExclusive - 1} years`;
}
