// Patients search and the patient overview: latest results, the chart, open flags and comments.

import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ALT, fakeApi, flag, insight, patient, renderAt, result, signedInAs, type Handler } from "./render";

afterEach(() => vi.unstubAllGlobals());

const page = (items: unknown[]) => ({ body: { items, total: items.length, limit: 50, offset: 0 } });
const alt = result({ id: 11, biomarker: ALT, value: "30", unit: "U/L", raw_name: "ALT", raw_value: "30", raw_unit: "U/L",
                     range_status: "normal", printed_range_text: null,
                     range_used: { id: 3, band: "men", low: "0", high: "41", high_is_cutoff: false, critical_low: null,
                                   critical_high: null, source: "Roche ALT insert", as_printed: null } });
const summary = { patient: patient(), latest_results: [alt, result()], open_flags: [flag()], open_insights: [insight()] };
const series = (points = [result()]) => ({ body: { patient_id: 30, biomarker: points[0]!.biomarker, points: points.map((r) => ({ result: r, flags: [] })) } });

function overviewApi(extra: Record<string, Handler> = {}) {
  return fakeApi({
    "GET /patients/30/summary": () => ({ body: summary }),
    "GET /patients/30/reports": () => ({ body: [] }),
    "GET /patients/30/series(\\?.*)?": ({ path }) => series(path.includes("biomarker=ALT") ? [alt] : [result()]),
    ...extra,
  });
}

describe("patients search", () => {
  it("searches when asked, and opens a patient from the list", async () => {
    signedInAs("clinician");
    const api = fakeApi({ "GET /patients\\?.*": ({ path }) => page(path.includes("q=0201") ? [patient()] : []) });
    renderAt("/patients");
    await screen.findByText("No patients yet");

    await userEvent.type(screen.getByLabelText("Patient reference"), "0201");
    expect(api.requests).toHaveLength(1); // typing alone sends nothing: every search is audited
    await userEvent.click(screen.getByRole("button", { name: "Search" }));

    const row = (await screen.findByRole("link", { name: "PT-0201" })).closest("tr")!;
    expect(within(row).getByText("Male")).toBeInTheDocument();
    expect(within(row).getByText("54")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "PT-0201" })).toHaveAttribute("href", "/patients/30");
  });

  it("never asks the API for a negative page from an edited address", async () => {
    signedInAs("clinician");
    const api = fakeApi({ "GET /patients\?.*": () => page([]) });
    renderAt("/patients?offset=-5");

    await screen.findByText("No patients yet");
    expect(api.requests[0]?.path).toContain("offset=0");
  });

  it("says when nothing matches", async () => {
    signedInAs("lab_scientist");
    fakeApi({ "GET /patients\\?.*": () => page([]) });
    renderAt("/patients?q=XX-9");

    expect(await screen.findByText("No patient reference matches “XX-9”")).toBeInTheDocument();
  });
});

describe("patient overview", () => {
  it("lists the latest results by panel and opens the chart on the test the server chooses", async () => {
    signedInAs("clinician");
    const api = overviewApi();
    renderAt("/patients/30");

    expect(await screen.findByRole("heading", { name: "PT-0201", level: 1 })).toBeInTheDocument();
    expect(screen.getByText("Male · 54 years", { exact: false })).toBeInTheDocument();
    const latest = within(screen.getByRole("region", { name: "Latest results" }));
    expect(latest.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["Liver", "Electrolytes"]);
    expect(latest.getByRole("button", { name: /Potassium/ })).toHaveAttribute("aria-pressed", "true");
    expect(await screen.findByRole("heading", { name: /Potassium over time/ })).toBeInTheDocument();
    // no test named: the server picks the most serious latest result (D-088)
    expect(api.requests.some((r) => r.path === "/patients/30/series")).toBe(true);
  });

  it("shows the 20 most serious open flags and the rest when asked (D-084)", async () => {
    signedInAs("clinician");
    const many = Array.from({ length: 25 }, (_, i) => flag({ id: 100 + i, reason: `Flag number ${i + 1}.` }));
    const api = overviewApi({
      "GET /patients/30/summary": () => ({ body: { ...summary, patient: patient({ open_flag_count: 25 }), open_flags: many.slice(0, 20) } }),
      "GET /patients/30/flags\\?limit=200&offset=0": () => ({ body: { items: many, total: 25, limit: 200, offset: 0 } }),
    });
    renderAt("/patients/30");

    const section = within(await screen.findByRole("region", { name: /Open flags/ }));
    expect(section.getByRole("heading", { level: 2 })).toHaveTextContent("Open flags 25");
    expect(section.getByText("Flag number 20.")).toBeInTheDocument();
    expect(section.queryByText("Flag number 21.")).not.toBeInTheDocument();
    expect(api.requests.some((r) => r.path.startsWith("/patients/30/flags"))).toBe(false); // nothing more until asked

    await userEvent.click(section.getByRole("button", { name: "Show all 25 open flags" }));

    expect(await section.findByText("Flag number 25.")).toBeInTheDocument();
    expect(section.queryByRole("button", { name: /Show all/ })).not.toBeInTheDocument();
  });

  it("reads every open flag again if one is acknowledged between pages, so none is skipped (R37-01)", async () => {
    signedInAs("clinician");
    const before = Array.from({ length: 205 }, (_, i) => flag({ id: 1000 + i, reason: `Flag number ${i + 1}.` }));
    const after = before.slice(1); // flag 1 acknowledged elsewhere after the first page was read
    let read = 0;
    const api = overviewApi({
      "GET /patients/30/summary": () => ({ body: { ...summary, patient: patient({ open_flag_count: 205 }), open_flags: before.slice(0, 20) } }),
      "GET /patients/30/flags\\?.*": ({ path }) => {
        const offset = Number(new URLSearchParams(path.split("?")[1]).get("offset"));
        const list = read++ === 0 ? before : after;
        return { body: { items: list.slice(offset, offset + 200), total: list.length, limit: 200, offset } };
      },
    });
    renderAt("/patients/30");

    const section = within(await screen.findByRole("region", { name: /Open flags/ }));
    await userEvent.click(section.getByRole("button", { name: "Show all 205 open flags" }));

    // Read naively, flag 202 (index 200 before, 199 after) would be in neither page.
    expect(await section.findByText("Flag number 202.")).toBeInTheDocument();
    expect(section.getByRole("heading", { level: 2 })).toHaveTextContent("Open flags 204");
    expect(section.queryByText("Flag number 1.")).not.toBeInTheDocument();
    expect(api.requests.filter((r) => r.path.startsWith("/patients/30/flags")).map((r) => r.path.split("offset=")[1]))
      .toEqual(["0", "200", "0", "200"]);
  });

  it("says why when the open flags keep changing while they are read (R38-01)", async () => {
    signedInAs("clinician");
    let read = 0;
    overviewApi({
      "GET /patients/30/summary": () => ({ body: { ...summary, patient: patient({ open_flag_count: 205 }), open_flags: [flag()] } }),
      "GET /patients/30/flags\\?.*": () => {
        const total = 205 + read++; // a new flag is raised between every two pages
        return { body: { items: [flag({ id: 5000 + read })], total, limit: 200, offset: 0 } };
      },
    });
    renderAt("/patients/30");

    const section = within(await screen.findByRole("region", { name: /Open flags/ }));
    await userEvent.click(section.getByRole("button", { name: "Show all 205 open flags" }));

    expect(await section.findByRole("alert")).toHaveTextContent("The open flags kept changing while they were read. Try again.");
    expect(read).toBe(6); // three tries of two pages, then no further retries
  });

  it("shows an error in the chart's place if the chart's code fails to download, and tries again (R38-02)", async () => {
    signedInAs("clinician");
    overviewApi();
    vi.doMock("../components/TrendChart", () => { throw new Error("Failed to fetch dynamically imported module"); });
    try {
      renderAt("/patients/30");
      const trend = within((await screen.findByRole("heading", { name: /Potassium over time/ })).closest("section")!);
      expect(await trend.findByRole("alert")).toHaveTextContent("Something went wrong while loading this.");
      expect(screen.getByRole("heading", { name: "PT-0201", level: 1 })).toBeInTheDocument(); // the page stays

      vi.doUnmock("../components/TrendChart");
      await userEvent.click(trend.getByRole("button", { name: "Try again" }));
      expect(await trend.findByText("Show the values as a table")).toBeInTheDocument();
    } finally {
      vi.doUnmock("../components/TrendChart");
    }
  });

  it("asks for the report history and the chart without waiting for the summary (D-084, D-088)", async () => {
    signedInAs("clinician");
    const asked: string[] = [];
    // The summary never arrives; the report history and the chart must still be asked for.
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      asked.push(url);
      return url.endsWith("/summary") ? new Promise(() => {}) : Promise.resolve(new Response("[]"));
    }));
    renderAt("/patients/30");

    await waitFor(() => expect(asked).toEqual(["/api/v1/patients/30/summary", "/api/v1/patients/30/reports",
                                               "/api/v1/patients/30/series"]));
    expect(screen.getByText("Loading patient")).toBeInTheDocument();
  });

  it("charts the test the user chooses, over the period chosen", async () => {
    signedInAs("clinician");
    const api = overviewApi();
    renderAt("/patients/30");

    await userEvent.click(await screen.findByRole("button", { name: /^ALT/ }));
    expect(await screen.findByRole("heading", { name: /ALT over time/ })).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Period"), "6");

    await waitFor(() => expect(api.requests.at(-1)?.path).toMatch(/^\/patients\/30\/series\?biomarker=ALT&from=\d{4}-\d{2}-\d{2}$/));
  });

  it("gives every charted value in a table as well, with what the file said", async () => {
    signedInAs("clinician");
    overviewApi({
      "GET /patients/30/series(\\?.*)?": () => series([
        result({ id: 1, collected_at: "2026-06-01T09:00:00+01:00", value: "4.2", raw_value: "4.2", range_status: "normal" }),
        result({ id: 2, value: "4.0", comparator: "<", raw_value: "<4.0", range_status: "critical_low", range_status_certain: false }),
      ]),
    });
    renderAt("/patients/30");

    const table = within(await screen.findByRole("table", { name: "Potassium results, oldest first" }));
    const rows = table.getAllByRole("row").slice(1);
    expect(rows).toHaveLength(2);
    expect(within(rows[0]!).getByText("Normal")).toBeInTheDocument();
    // a bound such as "<4.0" is never stated as certain (D-045)
    expect(within(rows[1]!).getByText("Possibly critical low")).toBeInTheDocument();
    // the value kept, and the value as the file gave it
    expect(within(rows[1]!).getAllByText("<4.0 mmol/L", { selector: "td" })).toHaveLength(2);
    expect(within(rows[1]!).getByText("3.5–5.1")).toBeInTheDocument();
  });

  it("marks a comment from a guidance-checked rule, and only that one (D-143)", async () => {
    signedInAs("clinician");
    overviewApi({
      "GET /patients/30/summary": () => ({ body: { ...summary, open_insights: [
        insight(), insight({ id: 41, rule_code: "R5", rule_name: "Pleural fluid ADA 40 U/L or higher", review_basis: "published_guidance" }),
      ] } }),
    });
    renderAt("/patients/30");

    const comments = within(await screen.findByRole("region", { name: /Open comments/ }));
    expect(await comments.findByText("Pleural fluid ADA 40 U/L or higher")).toBeInTheDocument();
    expect(comments.getAllByText("Checked against published guidance")).toHaveLength(1);
  });

  it("shows open comments with their label and source, and acknowledges one", async () => {
    signedInAs("clinician");
    let acknowledged = false;
    const api = overviewApi({
      "GET /patients/30/summary": () => ({ body: { ...summary, open_insights: acknowledged ? [] : [insight()] } }),
      "POST /insights/40/acknowledge": () => {
        acknowledged = true;
        return { body: insight({ status: "acknowledged" }) };
      },
    });
    renderAt("/patients/30");

    const comments = within(await screen.findByRole("region", { name: /Open comments/ }));
    expect(comments.getByText("Decision support. Not a diagnosis.")).toBeInTheDocument();
    expect(comments.getByText("EASL 2017 guideline")).toBeInTheDocument();
    await userEvent.click(comments.getByRole("button", { name: "Acknowledge comment: Hepatocellular pattern" }));
    const dialog = within(screen.getByRole("dialog", { name: "Acknowledge this comment" }));
    await userEvent.click(dialog.getByRole("button", { name: "Acknowledge comment" }));

    expect(await screen.findByText("Comment acknowledged")).toBeInTheDocument();
    expect(api.requests.find((r) => r.method === "POST")?.body).toEqual({ note: null });
    expect(await screen.findByText("No open comments")).toBeInTheDocument();
  });

  it("ignores a period it doesn't know in an edited address, and shows all results", async () => {
    signedInAs("clinician");
    const api = overviewApi();
    renderAt("/patients/30?period=abc");

    expect(await screen.findByRole("table", { name: "Potassium results, oldest first" })).toBeInTheDocument();
    expect(screen.getByLabelText("Period")).toHaveValue("");
    expect(api.requests.some((r) => r.path === "/patients/30/series")).toBe(true);
  });

  it("says when the patient doesn't exist", async () => {
    signedInAs("clinician");
    fakeApi({ "GET /patients/99/summary": () => ({ status: 404, body: { error: { code: "not_found", message: "There is no patient 99." } } }) });
    renderAt("/patients/99");

    expect(await screen.findByRole("alert")).toHaveTextContent("There is no patient 99.");
  });
});

const TG_BIOMARKER = { id: 16, code: "TG", name: "Triglycerides", panel: "lipids" as const, canonical_unit: "mmol/L", display_order: 16 };
/** Triglycerides printed as 150 mg/dL: 1.69 mmol/L, but High against NCEP's 150 mg/dL (D-075). */
const printedTg = result({
  id: 13, biomarker: TG_BIOMARKER, value: "1.69", raw_name: "Triglycerides", raw_value: "150", raw_unit: "mg/dL",
  range_status: "high", printed_range_text: null,
  conversion: { from_unit: "mg/dL", measured_as: "standard", multiplier: "0.01129", offset: "0", source: "triolein" },
  range_used: { id: 21, band: "adults", low: null, high: "1.70", high_is_cutoff: true, critical_low: null, critical_high: "11.30",
                source: "NCEP ATP III", as_printed: { unit: "mg/dL", low: null, high: "150", critical_low: null, critical_high: "1000" } },
});

describe("report detail", () => {
  it("shows the range used beside the lab's printed one, and how a value was converted", async () => {
    signedInAs("lab_scientist");
    const urea = result({
      id: 12, biomarker: { id: 8, code: "UREA", name: "Urea", panel: "renal", canonical_unit: "mmol/L", display_order: 1 },
      value: "6.07", raw_name: "BUN", raw_value: "17", raw_unit: "mg/dL", range_status: "normal", printed_range_text: null,
      conversion: { from_unit: "mg/dL", measured_as: "urea_nitrogen", multiplier: "0.357", offset: "0", source: "Tietz, BUN to urea" },
      range_used: { id: 9, band: "adults", low: "2.5", high: "7.8", high_is_cutoff: false, critical_low: null, critical_high: null, source: "Roche", as_printed: null },
    });
    fakeApi({
      "GET /reports/20": () => ({ body: {
        id: 20, patient: patient(), collected_at: "2026-10-01T09:00:00+01:00", age_at_collection_years: 54,
        source_report_ref: "R-55120", upload_id: 3, filename: "lab_export_oct.csv", layout: "l1",
        results: [result(), urea], flags: [flag()], insights: [],
      } }),
    });
    renderAt("/reports/20");

    expect(await screen.findByRole("heading", { name: /Report for PT-0201/, level: 1 })).toBeInTheDocument();
    expect(screen.getByText(/lab_export_oct\.csv \(layout L1\)/)).toBeInTheDocument();
    const potassium = screen.getByRole("rowheader", { name: "Potassium" }).closest("tr")!;
    expect(within(potassium).getByText("3.5–5.1")).toBeInTheDocument();
    expect(within(potassium).getByText("3.5-5.0")).toBeInTheDocument();
    expect(within(potassium).getByText("Critical high")).toBeInTheDocument();
    expect(screen.getByText(/Reported as “BUN 17 mg\/dL”, converted × 0\.357/)).toBeInTheDocument();
    // potassium came in the stored unit (× 1 + 0), so it has no conversion line (R23-01)
    expect(within(potassium).queryByText(/Reported as/)).not.toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: /Flags/ })).getByText(/above the critical limit/)).toBeInTheDocument();
    expect(screen.getByText("No comments on this report")).toBeInTheDocument();
  });

  it("shows the limits a result was compared with in the unit it was printed in (D-075)", async () => {
    signedInAs("lab_scientist");
    fakeApi({
      "GET /reports/20": () => ({ body: {
        id: 20, patient: patient(), collected_at: "2026-10-01T09:00:00+01:00", age_at_collection_years: 54,
        source_report_ref: "R-55121", upload_id: 3, filename: "lipids.csv", layout: "l1",
        results: [printedTg], flags: [], insights: [],
      } }),
    });
    renderAt("/reports/20");

    const row = within((await screen.findByRole("rowheader", { name: /Triglycerides/ })).closest("tr")!);
    expect(row.getByText("< 150 mg/dL")).toBeInTheDocument(); // not "< 1.70", which 1.69 would meet
    expect(row.getByText("adults, compared as printed")).toBeInTheDocument();
    expect(row.getByText("High")).toBeInTheDocument();
  });
});
