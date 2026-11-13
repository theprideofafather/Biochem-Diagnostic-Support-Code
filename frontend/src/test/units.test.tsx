// Small pieces checked on their own: an expired session, how values and times are written, the
// status tag and the interval strip.

import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api, onSignedOut, setToken } from "../api/client";
import { IntervalStrip, limitsFrom, rangeCaption } from "../components/IntervalStrip";
import { chartData } from "../components/TrendChart";
import { StatusTag } from "../components/StatusTag";
import { flagLook, formatCollected, formatDateTime, formatValue, rangeText, resultLook, STATUS } from "../lib/format";
import { result } from "./render";

describe("an expired session", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    setToken(null);
  });

  // The API refuses whichever token `sendAs` was in use; `switchTo` is signed in by the time it answers.
  async function refusal(sendAs: string | null, switchTo: string | null): Promise<number> {
    let answer!: (response: Response) => void;
    vi.stubGlobal("fetch", () => new Promise<Response>((resolve) => { answer = resolve; }));
    let signOuts = 0;
    const stop = onSignedOut(() => { signOuts += 1; });
    setToken(sendAs);
    const request = api("/flags").catch(() => undefined);
    setToken(switchTo);
    answer(new Response(JSON.stringify({ error: { code: "not_authenticated", message: "Sign in again." } }), { status: 401 }));
    await request;
    stop();
    return signOuts;
  }

  it("signs out the user whose token the API refused", async () => {
    expect(await refusal("token-a", "token-a")).toBe(1);
  });

  it("does not sign out the next user over a late refusal of the previous user's token", async () => {
    expect(await refusal("token-a", "token-b")).toBe(0);
  });

  it("does not report a session as ended when no one was signed in (R22-01)", async () => {
    expect(await refusal(null, null)).toBe(0);
  });
});

describe("values and times", () => {
  it("shows a value exactly as stored, never re-rounded", () => {
    expect(formatValue("6.90")).toBe("6.90");
    expect(formatValue("5", "<")).toBe("<5");
  });

  it("shows times on the lab's clock, whatever the computer's time zone", () => {
    // 08:00 UTC is 09:00 in Lagos (WAT, UTC+1, D-040).
    expect(formatDateTime("2026-10-01T08:00:00Z")).toContain("09:00");
  });

  it("shows a collection with no recorded time as its date alone (D-152)", () => {
    // A report with a date and no time is stored at midnight in Lagos: 23:00 UTC the day before.
    expect(formatCollected("2026-09-28T23:00:00Z")).toBe("29 Sept 2026");
    expect(formatCollected("2026-09-29T08:45:00Z")).toBe("29 Sept 2026, 09:45");
    expect(formatCollected("2026-09-28T23:01:00Z")).toContain("00:01");  // a real time just after midnight stays
  });
});

describe("status tag", () => {
  it("always says the status in words, not only in colour", () => {
    render(<StatusTag look={STATUS.critical_high} />);
    expect(screen.getByText("Critical high")).toBeInTheDocument();
  });

  it("names a change and a trend", () => {
    expect(flagLook("significant_change", "abnormal").label).toBe("Significant change");
    expect(flagLook("rising", "info").tone).toBe("info");
  });
});

describe("interval strip", () => {
  const limits = limitsFrom({ low: "3.5", high: "5.1", critical_low: "2.5", critical_high: "6.5" });

  it("says in words what it draws", () => {
    render(<IntervalStrip value="6.9" comparator="=" unit="mmol/L" limits={limits} />);
    expect(screen.getByRole("img")).toHaveAccessibleName(
      "6.9 mmol/L; reference 3.5 to 5.1 mmol/L, critical below 2.5, critical above 6.5");
  });

  it("puts a high value to the right of the band", () => {
    const { container } = render(<IntervalStrip value="6.9" comparator="=" unit="mmol/L" limits={limits} />);
    const band = container.querySelector(".strip-band")!;
    const bandEnd = Number(band.getAttribute("x")) + Number(band.getAttribute("width"));
    const marker = container.querySelector(".strip-marker")!.getAttribute("transform")!;
    expect(Number(/translate\(([\d.]+)/.exec(marker)![1])).toBeGreaterThan(bandEnd);
  });

  it("never paints a critical-only test as abnormal between its limits", () => {
    // Random glucose has critical limits only (D-014): between them it is "no reference range".
    const glucose = limitsFrom({ critical_low: "2.2", critical_high: "25" });
    const { container } = render(<IntervalStrip value="7.8" comparator="=" unit="mmol/L" limits={glucose} />);
    const fills = Array.from(container.querySelectorAll("rect.strip-zone")).map((r) => r.getAttribute("fill"));
    expect(fills).not.toContain("var(--color-abnormal-wash)");
    expect(rangeCaption(glucose, "mmol/L")).toBe("No reference range; critical below 2.2 or above 25 mmol/L");
  });

  it("captions the range in numbers", () => {
    expect(rangeCaption(limits, "mmol/L")).toBe("Reference 3.5–5.1 mmol/L");
    expect(rangeCaption(limitsFrom({ high: "5.2" }), "mmol/L")).toBe("Reference below 5.2 mmol/L");
  });

  it("draws nothing when there is no range to compare with", () => {
    const { container } = render(
      <IntervalStrip value="7.8" comparator="=" unit="mmol/L" limits={limitsFrom({})} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("ranges and statuses of results", () => {
  const range = { id: 1, band: "adults", low: null, high: null, high_is_cutoff: false, critical_low: null, critical_high: null, source: "" };

  it("writes a range as the rule it applies: inclusive limits, a strict cut-off", () => {
    expect(rangeText({ ...range, low: "3.5", high: "5.1" })).toBe("3.5–5.1");
    expect(rangeText({ ...range, high: "3.0", high_is_cutoff: true })).toBe("< 3.0");
    expect(rangeText({ ...range, high: "5.2" })).toBe("≤ 5.2");
    expect(rangeText({ ...range, low: "1.0" })).toBe("≥ 1.0");
    const criticalOnly = { ...range, critical_low: "2.5", critical_high: "25" }; // random glucose (D-014)
    expect(rangeText(criticalOnly)).toBe("No reference range");
    expect(rangeText(null)).toBe("No reference range");
  });

  it("calls an uncertain status possible, and a certain one plainly", () => {
    expect(resultLook({ range_status: "critical_low", range_status_certain: false }).label).toBe("Possibly critical low");
    expect(resultLook({ range_status: "critical_low", range_status_certain: true }).label).toBe("Critical low");
  });
});

describe("trend chart data", () => {
  const point = (id: number, day: string, low: string, high: string) => ({
    result: result({ id, collected_at: `2026-${day}T09:00:00+01:00`, value: "4.0",
                     range_used: { ...result().range_used!, low, high } }),
    flags: [],
  });
  const series = (points: ReturnType<typeof point>[]) => ({ patient_id: 30, biomarker: result().biomarker, points });

  it("shades each result's own range, so a changed range never redraws older results (D-002)", () => {
    const { points } = chartData(series([point(1, "01-10", "3.5", "5.1"), point(2, "06-10", "3.6", "5.0")]));
    expect(points.map((p) => p.band)).toEqual([[3.5, 5.1], [3.5, 5.1], [3.6, 5.0], [3.6, 5.0]]);
    // the first and last points only carry the band to the chart's edges; they have no value
    expect(points.map((p) => p.value)).toEqual([null, 4, 4, null]);
  });

  it("draws critical limits near the results, on round numbers", () => {
    // potassium: results and range 3.5–5.1, critical 2.5 and 6.5, each within one span of them
    const { yDomain, yTicks, offChart } = chartData(series([point(1, "01-10", "3.5", "5.1")]));
    expect(yDomain[0]).toBeLessThanOrEqual(2.5);
    expect(yDomain[1]).toBeGreaterThanOrEqual(6.5);
    expect(yTicks).toEqual([2, 3, 4, 5, 6, 7]);
    expect(offChart).toEqual({ below: [], above: [] });
  });

  it("names a far-off critical limit instead of flattening the results to fit it", () => {
    const urea = (id: number, value: string) => ({
      result: result({ id, value, range_used: { ...result().range_used!, low: "2.5", high: "7.8", critical_low: null, critical_high: "35.7" } }),
      flags: [],
    });
    const { yDomain, points, offChart } = chartData(series([urea(1, "4.1"), urea(2, "1.5")]));
    expect(yDomain[1]).toBeLessThan(15); // the results and the 2.5–7.8 band fill the chart
    expect(yDomain[0]).toBeLessThanOrEqual(1.5);
    expect(offChart).toEqual({ below: [], above: [35.7] });
    expect(points.every((p) => p.criticalHigh === null)).toBe(true);
  });

  it("draws the band a result was compared with: mg/dL limits converted as its value was (D-075)", () => {
    // LDL 130 mg/dL is High (D-075); its cut-off 130 mg/dL converts to 3.36, drawn as 3.4 like the value.
    const printed = result({
      id: 1, value: "3.4", conversion: { from_unit: "mg/dL", measured_as: "standard", multiplier: "0.02586", offset: "0", source: "x" },
      range_used: { ...result().range_used!, low: null, high: "3.4", high_is_cutoff: true, critical_low: null, critical_high: null,
                    as_printed: { unit: "mg/dL", low: null, high: "130", critical_low: null, critical_high: null } },
    });
    const { points } = chartData(series([{ result: printed, flags: [] }]));
    expect(points[1]!.band![1]).toBe(3.4); // the value sits on the cut-off line, as High says for "< 130"
  });

  it("rounds a converted limit as the value was, so a value on the cut-off is drawn on it (R32-01)", () => {
    // TG 150 mg/dL is stored as 1.69 and is High: the 150 mg/dL line must be at 1.69, not 1.6935 above it.
    const onCutOff = result({
      id: 1, value: "1.69", conversion: { from_unit: "mg/dL", measured_as: "standard", multiplier: "0.01129", offset: "0", source: "x" },
      range_used: { ...result().range_used!, low: null, high: "1.70", high_is_cutoff: true, critical_low: null, critical_high: "11.30",
                    as_printed: { unit: "mg/dL", low: null, high: "150", critical_low: null, critical_high: "1000" } },
    });
    const { points } = chartData(series([{ result: onCutOff, flags: [] }]));
    expect(points[1]!.band![1]).toBe(1.69);
    expect(chartData(series([{ result: onCutOff, flags: [] }])).offChart.above).toEqual([11.29]); // named, too far to draw
  });

  it("puts time ticks on the first of the month, evenly spaced", () => {
    const { xTicks } = chartData(series([point(1, "01-10", "3.5", "5.1"), point(2, "10-10", "3.5", "5.1")]));
    const lagos = new Intl.DateTimeFormat("en-GB", { timeZone: "Africa/Lagos", day: "numeric" });
    expect(xTicks.length).toBeGreaterThan(1);
    expect(xTicks.every((t) => lagos.format(t) === "1")).toBe(true);
    const gaps = xTicks.slice(1).map((t, i) => Math.round((t - xTicks[i]!) / 86_400_000 / 30));
    expect(new Set(gaps).size).toBe(1);
  });

  it("never leaves the time axis blank for results close together (R24-01)", () => {
    const lagosMidnight = (t: number) => (t + 3_600_000) % 86_400_000 === 0;
    for (const days of [["10-05", "10-20"], ["10-16"], ["10-16", "10-16"]]) {
      const { xTicks, xUnit } = chartData(series(days.map((d, i) => point(i + 1, d, "3.5", "5.1"))));
      expect(xTicks.length, days.join(" and ")).toBeGreaterThanOrEqual(2);
      expect(xUnit).toBe("day");
      expect(xTicks.every(lagosMidnight)).toBe(true);
    }
  });

  it("gives a single result a time axis of its own", () => {
    const { xDomain } = chartData(series([point(1, "01-10", "3.5", "5.1")]));
    expect(xDomain[1] - xDomain[0]).toBeGreaterThan(0);
  });
});
