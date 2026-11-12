// Coded results (D-145): a GeneXpert or smear result is shown as its answer, never its rank; its
// status reads Abnormal or Critical; its flag has no number line; and its results are listed, not charted.

import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Biomarker } from "../api/types";
import { fakeApi, flag, insight, patient, renderAt, result, signedInAs } from "./render";

afterEach(() => vi.unstubAllGlobals());

const XPERT: Biomarker = { id: 21, code: "XPERT", name: "GeneXpert MTB/RIF", panel: "respiratory", canonical_unit: "", display_order: 21 };
const RESISTANT = "MTB detected, rifampicin resistance detected";
const xpert = result({
  id: 51, biomarker: XPERT, value: "4", unit: "", answer: RESISTANT, range_status: "critical_high",
  raw_name: "GeneXpert MTB/RIF", raw_value: "MTB DETECTED LOW; RIF Resistance DETECTED", raw_unit: "",
  range_used: { id: 9, band: "adults", low: null, high: "2", high_is_cutoff: true, critical_low: null,
                critical_high: "4", source: "WHO", as_printed: null },
});
const xpertFlag = flag({ id: 61, biomarker_code: "XPERT", biomarker_name: "GeneXpert MTB/RIF", value: "4", unit: "",
  answer: RESISTANT, category: "critical_high", severity: "critical",
  evidence: { high: "2", high_is_cutoff: true, critical_high: "4", certain: true },
  reason: `GeneXpert MTB/RIF: ${RESISTANT}. This is a critical finding.` });

function api() {
  return fakeApi({
    "GET /patients/30/summary": () => ({ body: { patient: patient(), latest_results: [result(), xpert],
      open_flags: [xpertFlag], open_insights: [insight()] } }),
    "GET /patients/30/reports": () => ({ body: [] }),
    "GET /patients/30/series\\?biomarker=XPERT.*": () => ({ body: { patient_id: 30, biomarker: XPERT,
      points: [{ result: xpert, flags: [xpertFlag] }] } }),
    "GET /patients/30/series(\\?.*)?": () => ({ body: { patient_id: 30, biomarker: result().biomarker,
      points: [{ result: result(), flags: [] }] } }),
  });
}

describe("coded results", () => {
  it("shows the answer and a Critical status, never the rank", async () => {
    signedInAs("clinician");
    api();
    renderAt("/patients/30");

    const latest = within(await screen.findByRole("button", { name: /^GeneXpert MTB\/RIF/ }));
    expect(latest.getByText(RESISTANT)).toBeInTheDocument();
    expect(latest.getByText("Critical")).toBeInTheDocument();
    expect(latest.queryByText("4")).not.toBeInTheDocument();
  });

  it("shows a coded flag as its finding, without a number line", async () => {
    signedInAs("clinician");
    api();
    renderAt("/patients/30");

    const flags = within(await screen.findByRole("region", { name: /Open flags/ }));
    expect(flags.getByText(RESISTANT)).toBeInTheDocument();
    expect(flags.getByText(/This is a critical finding/)).toBeInTheDocument();
    expect(flags.queryByRole("img")).not.toBeInTheDocument();  // the interval strip is for numbers
    expect(flags.queryByText(/Reference/)).not.toBeInTheDocument();  // nor the limits, which are ranks (R68-01)
  });

  it("lists a coded test's results instead of charting them", async () => {
    signedInAs("clinician");
    api();
    renderAt("/patients/30");

    await userEvent.click(await screen.findByRole("button", { name: /^GeneXpert MTB\/RIF/ }));

    expect(await screen.findByText(/reports a finding, not a number/)).toBeInTheDocument();
    const table = within(screen.getByRole("table", { name: "GeneXpert MTB/RIF results, oldest first" }));
    expect(table.getByText(RESISTANT)).toBeInTheDocument();
    expect(table.getByText("MTB DETECTED LOW; RIF Resistance DETECTED")).toBeInTheDocument();
  });
});
