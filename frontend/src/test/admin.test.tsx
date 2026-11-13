// The admin screens against a fake API: users, reference ranges, thresholds, aliases, comment
// rules and the audit log.

import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Biomarker, RangeAdmin, Threshold, UserAdmin } from "../api/types";
import { fakeApi, POTASSIUM, renderAt, signedInAs } from "./render";

afterEach(() => vi.unstubAllGlobals());

const page = (items: unknown[]) => ({ body: { items, total: items.length, limit: 50, offset: 0 } });
const HDL: Biomarker = { id: 7, code: "HDL", name: "HDL cholesterol", panel: "lipids", canonical_unit: "mmol/L", display_order: 15 };
const UREA: Biomarker = { id: 8, code: "UREA", name: "Urea", panel: "renal", canonical_unit: "mmol/L", display_order: 6 };
const RANDOM_GLUCOSE: Biomarker = { id: 9, code: "GLU_R", name: "Glucose, random", panel: "glycaemic", canonical_unit: "mmol/L", display_order: 18 };
const BIOMARKERS: Biomarker[] = [POTASSIUM, { id: 6, code: "LDL", name: "LDL cholesterol", panel: "lipids", canonical_unit: "mmol/L", display_order: 14 },
                                 HDL, UREA, RANDOM_GLUCOSE];
const posted = (api: ReturnType<typeof fakeApi>, method = "POST") => api.requests.filter((r) => r.method === method);

const lola: UserAdmin = { id: 2, email: "lab@example.org", full_name: "Lola Lab", role: "lab_scientist", is_active: true, created_at: "2026-10-28T09:00:00+01:00" };
const range: RangeAdmin = {
  id: 14, biomarker_code: "K", sex: "any", age_min_years: 18, age_max_years: 131, low: "3.5", high: "5.1", high_is_cutoff: false,
  critical_low: "2.5", critical_high: "6.5", conventional_unit: null, conventional_low: null, conventional_high: null,
  conventional_critical_low: null, conventional_critical_high: null, source: "Roche ISE insert; Stage 2 sheet",
  valid_from: "2026-10-28T09:00:00+01:00", retired_at: null, created_by: 1,
};
const NO_CONVENTIONAL = { conventional_unit: null, conventional_low: null, conventional_high: null,
                          conventional_critical_low: null, conventional_critical_high: null };

describe("users", () => {
  it("signs an admin out who removes their own admin role (R28-02)", async () => {
    signedInAs("admin");
    const ada: UserAdmin = { ...lola, id: 1, email: "admin@example.org", full_name: "Ada Admin", role: "admin" };
    fakeApi({ "GET /users\\?.*": () => page([ada]), "PATCH /users/1": () => ({ body: { ...ada, role: "clinician" } }) });
    renderAt("/admin/users");

    await userEvent.click(await screen.findByRole("button", { name: "Edit Ada Admin" }));
    const dialog = within(screen.getByRole("dialog", { name: "Edit Ada Admin" }));
    await userEvent.selectOptions(dialog.getByLabelText("Role"), "clinician");
    await userEvent.click(dialog.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByText("Your own account changed. Sign in again to carry on.")).toBeInTheDocument();
  });

  it("sends a new password exactly as typed, spaces included (R28-02)", async () => {
    signedInAs("admin");
    const api = fakeApi({ "GET /users\\?.*": () => page([lola]), "PATCH /users/2": () => ({ body: lola }) });
    renderAt("/admin/users");

    await userEvent.click(await screen.findByRole("button", { name: "Edit Lola Lab" }));
    const dialog = within(screen.getByRole("dialog", { name: "Edit Lola Lab" }));
    await userEvent.type(dialog.getByLabelText(/New password/), "a long password ");
    await userEvent.click(dialog.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(posted(api, "PATCH")[0]?.body).toEqual({ password: "a long password " }));
  });

  it("adds a user with the details typed", async () => {
    signedInAs("admin");
    const api = fakeApi({ "GET /users\\?.*": () => page([lola]), "POST /users": ({ body }) => ({ status: 201, body: { ...lola, ...(body as object), id: 9 } }) });
    renderAt("/admin/users");

    await userEvent.click(await screen.findByText("Add a user"));
    await userEvent.type(screen.getByLabelText("Full name"), "Dayo Clinician");
    await userEvent.type(screen.getByLabelText("Email"), "doc2@example.org");
    await userEvent.selectOptions(screen.getByLabelText("Role"), "clinician");
    await userEvent.type(screen.getByLabelText(/^Password/), "a long password");
    await userEvent.click(screen.getByRole("button", { name: "Add user" }));

    await waitFor(() => expect(posted(api)[0]?.body).toEqual(
      { full_name: "Dayo Clinician", email: "doc2@example.org", role: "clinician", password: "a long password" }));
    expect(await screen.findByText("Dayo Clinician added")).toBeInTheDocument();
  });

  it("sends only what changed, and shows the API's refusal in its own words", async () => {
    signedInAs("admin");
    const api = fakeApi({
      "GET /users\\?.*": () => page([lola]),
      "PATCH /users/2": () => ({ status: 422, body: { error: { code: "invalid_request", message: "The last active admin can't be deactivated." } } }),
    });
    renderAt("/admin/users");

    await userEvent.click(await screen.findByRole("button", { name: "Edit Lola Lab" }));
    const dialog = within(screen.getByRole("dialog", { name: "Edit Lola Lab" }));
    await userEvent.click(dialog.getByLabelText(/Active/));
    await userEvent.click(dialog.getByRole("button", { name: "Save changes" }));

    expect(await dialog.findByRole("alert")).toHaveTextContent("The last active admin can't be deactivated.");
    expect(posted(api, "PATCH")[0]?.body).toEqual({ is_active: false });
  });

  it("sends a corrected email, and no email when only its capitals differ (D-139)", async () => {
    signedInAs("admin");
    const api = fakeApi({ "GET /users\?.*": () => page([lola]), "PATCH /users/2": () => ({ body: lola }) });
    renderAt("/admin/users");

    await userEvent.click(await screen.findByRole("button", { name: "Edit Lola Lab" }));
    let dialog = within(screen.getByRole("dialog", { name: "Edit Lola Lab" }));
    await userEvent.clear(dialog.getByLabelText("Email"));
    await userEvent.type(dialog.getByLabelText("Email"), " Lola.Right@Example.org ");
    await userEvent.click(dialog.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(posted(api, "PATCH")[0]?.body).toEqual({ email: "lola.right@example.org" }));

    await userEvent.click(await screen.findByRole("button", { name: "Edit Lola Lab" }));
    dialog = within(screen.getByRole("dialog", { name: "Edit Lola Lab" }));
    await userEvent.clear(dialog.getByLabelText("Email"));
    await userEvent.type(dialog.getByLabelText("Email"), lola.email.toUpperCase());
    await userEvent.click(dialog.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(posted(api, "PATCH")).toHaveLength(1);
  });
});

describe("reference ranges", () => {
  it("adds a range as typed, with the range it replaces, in one change", async () => {
    signedInAs("admin");
    const api = fakeApi({
      "GET /biomarkers": () => ({ body: BIOMARKERS }),
      "GET /reference-ranges\\?.*": () => page([range]),
      "POST /reference-ranges": () => ({ status: 201, body: [range] }),
    });
    renderAt("/admin/ranges");

    await userEvent.click(await screen.findByText("Add or replace a range"));
    const form = within(screen.getByRole("button", { name: "Save range" }).closest("form")!);
    await userEvent.selectOptions(form.getByLabelText("Test"), "K");
    await userEvent.type(form.getByLabelText("Low limit"), "3.4");
    await userEvent.type(form.getByLabelText("High limit"), "5.3");
    await userEvent.type(form.getByLabelText("Critical low"), "2.5");
    await userEvent.type(form.getByLabelText("Critical high"), "6.5");
    await userEvent.type(form.getByLabelText("Source"), "New Roche ISE insert, 2026");
    await userEvent.click(await form.findByLabelText(/Any, 18–130 years: 3.5–5.1/));
    await userEvent.click(form.getByRole("button", { name: "Save range" }));

    await waitFor(() => expect(posted(api)[0]?.body).toEqual({
      ranges: [{ biomarker_code: "K", sex: "any", age_min_years: 18, age_max_years: 131, low: "3.4", high: "5.3",
                 high_is_cutoff: false, critical_low: "2.5", critical_high: "6.5", ...NO_CONVENTIONAL,
                 source: "New Roche ISE insert, 2026" }],
      replaces: [14],
    }));
  });

  it("shows mg/dL limits only where the range has them, and in the list of ranges to replace (R31-01, R31-02)", async () => {
    signedInAs("admin");
    const glucose: RangeAdmin = { ...range, id: 31, biomarker_code: "GLU_R", low: null, high: null, critical_low: "2.2",
                                  critical_high: "25.0", conventional_unit: "mg/dL", conventional_critical_low: "40",
                                  conventional_critical_high: "450" };
    fakeApi({ "GET /biomarkers": () => ({ body: BIOMARKERS }), "GET /reference-ranges\\?.*": () => page([glucose]) });
    renderAt("/admin/ranges");

    const row = within((await screen.findByRole("rowheader", { name: "GLU_R" })).closest("tr")!);
    expect(row.queryByText(/No reference range mg\/dL/)).not.toBeInTheDocument();
    expect(row.getByText("≤ 40 or ≥ 450 mg/dL")).toBeInTheDocument();

    await userEvent.click(screen.getByText("Add or replace a range"));
    const form = within(screen.getByRole("button", { name: "Save range" }).closest("form")!);
    await userEvent.selectOptions(form.getByLabelText("Test"), "GLU_R");
    expect(await form.findByLabelText(/in mg\/dL: No reference range, critical ≤ 40 or ≥ 450/)).toBeInTheDocument();
  });

  it("shows and sends a lipid's limits in mg/dL as well (D-075)", async () => {
    signedInAs("admin");
    const tg: RangeAdmin = { ...range, id: 30, biomarker_code: "TG", low: null, high: "1.70", high_is_cutoff: true,
                             critical_low: null, critical_high: "11.30", conventional_unit: "mg/dL", conventional_high: "150",
                             conventional_critical_high: "1000" };
    const api = fakeApi({
      "GET /biomarkers": () => ({ body: BIOMARKERS }),
      "GET /reference-ranges\\?.*": () => page([tg]),
      "POST /reference-ranges": () => ({ status: 201, body: [tg] }),
    });
    renderAt("/admin/ranges");

    const row = within((await screen.findByRole("rowheader", { name: "TG" })).closest("tr")!);
    expect(row.getByText("< 150 mg/dL")).toBeInTheDocument();
    expect(row.getByText("≥ 1000 mg/dL")).toBeInTheDocument();

    await userEvent.click(screen.getByText("Add or replace a range"));
    const form = within(screen.getByRole("button", { name: "Save range" }).closest("form")!);
    await userEvent.selectOptions(form.getByLabelText("Test"), "LDL");
    await userEvent.type(form.getByLabelText("High limit"), "3.4");
    await userEvent.type(form.getByLabelText("Conventional unit"), "mg/dL");
    await userEvent.type(form.getByLabelText("High, in that unit"), "130");
    await userEvent.type(form.getByLabelText("Source"), "NCEP ATP III");
    await userEvent.click(form.getByRole("button", { name: "Save range" }));

    await waitFor(() => expect(posted(api)[0]?.body).toEqual({
      ranges: [{ biomarker_code: "LDL", sex: "any", age_min_years: 18, age_max_years: 131, low: null, high: "3.4",
                 high_is_cutoff: false, critical_low: null, critical_high: null, ...NO_CONVENTIONAL,
                 conventional_unit: "mg/dL", conventional_high: "130", source: "NCEP ATP III" }],
      replaces: [],
    }));
  });

  it("retires a range only after asking, and shows why the API refused", async () => {
    signedInAs("admin");
    const api = fakeApi({
      "GET /biomarkers": () => ({ body: BIOMARKERS }),
      "GET /reference-ranges\\?.*": () => page([range]),
      "POST /reference-ranges/14/retire": () => ({ status: 422, body: { error: { code: "invalid_request", message: "Adults aged 18–130 (any sex) would have no K range." } } }),
    });
    renderAt("/admin/ranges");

    await userEvent.click(await screen.findByRole("button", { name: "Retire K range 14" }));
    const dialog = within(screen.getByRole("dialog", { name: "Retire this range?" }));
    expect(posted(api)).toEqual([]);
    await userEvent.click(dialog.getByRole("button", { name: "Retire range" }));

    expect(await dialog.findByRole("alert")).toHaveTextContent("would have no K range");
  });
});

describe("reference ranges, several in one change", () => {
  it("splits one range for both sexes into one for men and one for women (R28-04)", async () => {
    signedInAs("admin");
    const both: RangeAdmin = { ...range, id: 20, biomarker_code: "HDL", low: "1.00", high: null, critical_low: null, critical_high: null };
    const api = fakeApi({
      "GET /biomarkers": () => ({ body: BIOMARKERS }),
      "GET /reference-ranges\\?.*": () => page([both]),
      "POST /reference-ranges": () => ({ status: 201, body: [both] }),
    });
    renderAt("/admin/ranges");

    await userEvent.click(await screen.findByText("Add or replace a range"));
    const form = within(screen.getByRole("button", { name: "Save range" }).closest("form")!);
    await userEvent.selectOptions(form.getByLabelText("Test"), "HDL");
    await userEvent.type(form.getByLabelText("Low limit"), "1.00");
    await userEvent.click(form.getByRole("button", { name: "Add another range to this change" }));
    const first = within(form.getByRole("group", { name: "Range 1" }));
    const second = within(form.getByRole("group", { name: "Range 2" }));
    expect(first.getByLabelText("Low limit")).toHaveValue("1.00"); // kept when the second range appeared
    await userEvent.selectOptions(first.getByLabelText("Sex"), "M");
    await userEvent.selectOptions(second.getByLabelText("Sex"), "F");
    await userEvent.type(second.getByLabelText("Low limit"), "1.20");
    await userEvent.type(form.getByLabelText("Source"), "IDF 2006; Stage 2 sheet");
    await userEvent.click(await form.findByLabelText(/Any, 18–130 years/));
    await userEvent.click(form.getByRole("button", { name: "Save range" }));

    const row = { biomarker_code: "HDL", age_min_years: 18, age_max_years: 131, high: null, high_is_cutoff: false,
                  critical_low: null, critical_high: null, ...NO_CONVENTIONAL, source: "IDF 2006; Stage 2 sheet" };
    await waitFor(() => expect(posted(api)[0]?.body).toEqual({
      ranges: [{ ...row, sex: "M", low: "1.00" }, { ...row, sex: "F", low: "1.20" }], replaces: [20],
    }));
  });
});

describe("reference ranges, refused", () => {
  it("keeps what was typed in every range when the API refuses the change (R30-01)", async () => {
    signedInAs("admin");
    const both: RangeAdmin = { ...range, id: 20, biomarker_code: "HDL", low: "1.00", high: null, critical_low: null, critical_high: null };
    const api = fakeApi({
      "GET /biomarkers": () => ({ body: BIOMARKERS }),
      "GET /reference-ranges\\?.*": () => page([both]),
      "POST /reference-ranges": () => ({ status: 422, body: { error: { code: "invalid_request", message: "HDL F 18–130 years overlaps HDL M 18–130 years" } } }),
    });
    renderAt("/admin/ranges");

    await userEvent.click(await screen.findByText("Add or replace a range"));
    const form = within(screen.getByRole("button", { name: "Save range" }).closest("form")!);
    await userEvent.selectOptions(form.getByLabelText("Test"), "HDL");
    await userEvent.type(form.getByLabelText("Low limit"), "1.00");
    await userEvent.click(form.getByRole("button", { name: "Add another range to this change" }));
    const second = within(form.getByRole("group", { name: "Range 2" }));
    await userEvent.selectOptions(second.getByLabelText("Sex"), "F");
    await userEvent.clear(second.getByLabelText("From age"));
    await userEvent.type(second.getByLabelText("From age"), "40");
    await userEvent.type(second.getByLabelText("Low limit"), "1.20");
    await userEvent.type(second.getByLabelText("Critical high"), "5.0");
    await userEvent.type(form.getByLabelText("Source"), "IDF 2006");
    await userEvent.click(form.getByRole("button", { name: "Save range" }));

    await waitFor(() => expect(posted(api)).toHaveLength(1));
    expect(await form.findByText(/overlaps HDL M/)).toBeInTheDocument();
    const first = within(form.getByRole("group", { name: "Range 1" }));
    expect(first.getByLabelText("Low limit")).toHaveValue("1.00");
    expect(second.getByLabelText("Sex")).toHaveValue("F");
    expect(second.getByLabelText("From age")).toHaveValue(40);
    expect(second.getByLabelText("Low limit")).toHaveValue("1.20");
    expect(second.getByLabelText("Critical high")).toHaveValue("5.0");
    expect(form.getByLabelText("Source")).toHaveValue("IDF 2006");
  });
});

describe("analysis thresholds", () => {
  it("offers no thresholds for random glucose, and says when the current settings can't be loaded (R28-03)", async () => {
    signedInAs("admin");
    fakeApi({
      "GET /biomarkers": () => ({ body: BIOMARKERS }),
      "GET /analysis-thresholds\\?biomarker=K.*": () => ({ status: 500, body: { error: { code: "server_error", message: "Database unavailable." } } }),
      "GET /analysis-thresholds\\?.*": () => page([]),
    });
    renderAt("/admin/thresholds");

    await userEvent.click(await screen.findByText("Set a test's thresholds"));
    const choose = screen.getAllByLabelText("Test")[0]!;
    expect(within(choose).queryByRole("option", { name: /Glucose, random/ })).toBeNull();
    await userEvent.selectOptions(choose, "K");

    expect(await screen.findByText(/Database unavailable/)).toBeInTheDocument();
    expect(screen.queryByText("This test has no active settings yet.")).toBeNull();
    expect(screen.queryByRole("button", { name: "Save thresholds" })).toBeNull();
  });

  it("fills the form with the test's current settings, so one value can be changed", async () => {
    signedInAs("admin");
    const current: Threshold = {
      id: 3, biomarker_code: "K", delta_abs: "1.0", delta_pct: "20", delta_rule: "either", delta_max_days: 7,
      trend_slope_per_30_days: "0.3", trend_window_n: 5, trend_min_points: 3, trend_min_span_days: 14, trend_max_age_days: 730,
      delta_source: "Stage 3 sheet B", trend_source: "Stage 3 sheet C", valid_from: "2026-10-28T09:00:00+01:00", retired_at: null, created_by: 1,
    };
    const api = fakeApi({
      "GET /biomarkers": () => ({ body: BIOMARKERS }),
      "GET /analysis-thresholds\\?.*": () => page([current]),
      "POST /analysis-thresholds": ({ body }) => ({ status: 201, body: { ...current, ...(body as object), id: 4 } }),
    });
    renderAt("/admin/thresholds");

    await userEvent.click(await screen.findByText("Set a test's thresholds"));
    await userEvent.selectOptions(screen.getAllByLabelText("Test")[0]!, "K");
    const change = await screen.findByLabelText(/Change of at least/);
    expect(change).toHaveValue("1.0");
    await userEvent.clear(change);
    await userEvent.type(change, "0.8");
    await userEvent.click(screen.getByRole("button", { name: "Save thresholds" }));

    await waitFor(() => expect(posted(api)[0]?.body).toEqual({
      biomarker_code: "K", delta_rule: "either", delta_abs: "0.8", delta_pct: "20", trend_slope_per_30_days: "0.3",
      delta_max_days: 7, trend_window_n: 5, trend_min_points: 3, trend_min_span_days: 14, trend_max_age_days: 730,
      delta_source: "Stage 3 sheet B", trend_source: "Stage 3 sheet C",
    }));
  });
});

describe("aliases, rules and the audit log", () => {
  it("adds a name for the test chosen", async () => {
    signedInAs("admin");
    const api = fakeApi({
      "GET /biomarkers": () => ({ body: BIOMARKERS }),
      "GET /biomarkers/5/aliases": () => ({ body: [{ id: 1, biomarker_id: 5, alias: "K+", measured_as: "standard" }] }),
      "POST /biomarkers/5/aliases": ({ body }) => ({ status: 201, body: { id: 2, biomarker_id: 5, ...(body as object) } }),
    });
    renderAt("/admin/aliases?biomarker=K");

    expect(await screen.findByText("K+")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/New name/), "Pot.");
    await userEvent.click(screen.getByRole("button", { name: "Add name" }));

    await waitFor(() => expect(posted(api)[0]?.body).toEqual({ alias: "Pot.", measured_as: "standard" }));
  });

  it("never sends a kind chosen for one test with a name for another (R28-01)", async () => {
    signedInAs("admin");
    const api = fakeApi({
      "GET /biomarkers": () => ({ body: BIOMARKERS }),
      "GET /biomarkers/8/aliases": () => ({ body: [{ id: 3, biomarker_id: 8, alias: "BUN", measured_as: "urea_nitrogen" }] }),
      "GET /biomarkers/5/aliases": () => ({ body: [] }),
      "POST /biomarkers/5/aliases": ({ body }) => ({ status: 201, body: { id: 4, biomarker_id: 5, ...(body as object) } }),
    });
    renderAt("/admin/aliases?biomarker=UREA");

    expect(await screen.findByText("BUN")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText(/Measured as/), "urea_nitrogen");
    await userEvent.selectOptions(screen.getByLabelText("Test"), "K");
    await userEvent.type(await screen.findByLabelText(/New name/), "Kalium");
    await userEvent.click(screen.getByRole("button", { name: "Add name" }));

    await waitFor(() => expect(posted(api)[0]?.body).toEqual({ alias: "Kalium", measured_as: "standard" }));
  });

  const d1 = { code: "D1", name: "Hepatocellular pattern", condition: {}, message: "ALT and AST both high.", source_reference: "EASL 2017",
    expert_reviewed_by: "Consulting MLS", expert_reviewed_at: "2026-10-28T09:00:00+01:00", review_basis: "expert" as const,
    guidance_checked_at: null, is_active: true, version: 1, retired_at: null };

  it("says a guidance rule was checked against published guidance, and names no reviewer (D-143)", async () => {
    signedInAs("admin");
    const r5 = { ...d1, code: "R5", name: "Pleural fluid ADA 40 U/L or higher", review_basis: "published_guidance" as const,
      expert_reviewed_by: null, expert_reviewed_at: null, guidance_checked_at: "2026-11-10T00:00:00+01:00" };
    fakeApi({ "GET /insight-rules\\?.*": () => ({ body: [d1, r5] }) });
    renderAt("/admin/rules");

    expect(await screen.findByText(/checked against published guidance/)).toBeInTheDocument();
    expect(screen.getAllByText(/by Consulting MLS/)).toHaveLength(1);  // D1 only
  });

  it("shows the comment rules with no way to change them", async () => {
    signedInAs("admin");
    fakeApi({ "GET /insight-rules\\?.*": () => ({ body: [d1] }) });
    renderAt("/admin/rules");

    expect(await screen.findByText("Hepatocellular pattern")).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /add|save|edit/i })).not.toBeInTheDocument();
  });

  it("shows a rule's replaced versions only when asked (D-111)", async () => {
    signedInAs("admin");
    const replaced = { ...d1, message: "The old wording.", is_active: false, retired_at: "2026-11-01T10:00:00+01:00" };
    const api = fakeApi({
      "GET /insight-rules\\?include_retired=false": () => ({ body: [{ ...d1, version: 2 }] }),
      "GET /insight-rules\\?include_retired=true": () => ({ body: [{ ...d1, version: 2 }, replaced] }),
    });
    renderAt("/admin/rules");
    expect(await screen.findByText(/version 2 · active/)).toBeInTheDocument();
    expect(screen.queryByText("The old wording.")).not.toBeInTheDocument();

    await userEvent.click(screen.getByLabelText("Show replaced versions too"));

    expect(await screen.findByText("The old wording.")).toBeInTheDocument();
    expect(screen.getByText(/version 1 · replaced/)).toBeInTheDocument();
    expect(api.requests.map((r) => r.path)).toContain("/insight-rules?include_retired=true");
  });

  it("asks the API for the audit entries filtered", async () => {
    signedInAs("admin");
    const api = fakeApi({ "GET /users\\?.*": () => page([lola]), "GET /audit-log\\?.*": () => page([]) });
    renderAt("/admin/audit");

    await screen.findByRole("option", { name: "Lola Lab (lab@example.org)" });
    await userEvent.selectOptions(screen.getByLabelText("User"), "2");
    await userEvent.selectOptions(screen.getByLabelText("Action"), "reject_record");
    await userEvent.type(screen.getByLabelText("From"), "2026-10-01");
    await userEvent.click(screen.getByRole("button", { name: "Filter" }));

    await waitFor(() => expect(api.requests.at(-1)?.path).toBe("/audit-log?limit=50&offset=0&user_id=2&action=reject_record&from=2026-10-01"));
    expect(await screen.findByText("No entries match these filters")).toBeInTheDocument();
  });

  it("names the patient behind a record by reference, keeping the record id", async () => {
    // D-121: "patients 45" alone could only be matched through the address bar.
    signedInAs("admin");
    const entry = { id: 1, at: "2026-11-04T20:55:00+01:00", user_id: 2, user_email: "lab@example.org", details: {} };
    fakeApi({
      "GET /users\\?.*": () => page([lola]),
      "GET /audit-log\\?.*": () => page([
        { ...entry, action: "view_patient_summary", entity_type: "patients", entity_id: 45, patient_ref: "TRND-0001" },
        { ...entry, id: 2, action: "login", entity_type: "users", entity_id: 2, patient_ref: null },
      ]),
    });
    renderAt("/admin/audit");

    const rows = await screen.findAllByRole("row");  // the header row first
    expect(within(rows[1]!).getByText("TRND-0001")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("patients 45")).toBeInTheDocument();
    expect(within(rows[2]!).getByText("users 2")).toBeInTheDocument();
  });

  it("shows a user filter from the address as chosen, once the users have loaded", async () => {
    signedInAs("admin");
    fakeApi({ "GET /users\\?.*": () => page([lola]), "GET /audit-log\\?.*": () => page([]) });
    renderAt("/admin/audit?user_id=2");

    await screen.findByRole("option", { name: "Lola Lab (lab@example.org)" });
    expect(screen.getByLabelText("User")).toHaveValue("2");
  });
});
