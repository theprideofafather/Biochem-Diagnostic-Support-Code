// Renders the app at an address with a fake API behind it. The fake answers with the backend's
// own shapes and records every request, so a test can check what was sent.

import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";

import { makeQueryClient, AppRoutes } from "../App";
import type { Biomarker, Flag, Insight, Patient, Result, Role, User } from "../api/types";
import { AnnouncerProvider } from "../components/Announcer";
import { AuthProvider } from "../auth/AuthContext";

export type Handler = (request: { method: string; path: string; body: unknown }) => { status?: number; body: unknown };

export interface FakeApi {
  requests: { method: string; path: string; body: unknown }[];
}

export function fakeApi(routes: Record<string, Handler>): FakeApi {
  const requests: FakeApi["requests"] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET";
    const path = url.replace(/^\/api\/v1/, "");
    const body = typeof init.body === "string" ? JSON.parse(init.body) : init.body;
    requests.push({ method, path, body });
    const key = Object.keys(routes).find((pattern) => new RegExp(`^${pattern}$`).test(`${method} ${path}`));
    if (!key) return new Response(JSON.stringify({ error: { code: "not_found", message: `No fake for ${method} ${path}` } }), { status: 404 });
    const answer = routes[key]!({ method, path, body });
    return new Response(JSON.stringify(answer.body), { status: answer.status ?? 200 });
  }));
  return { requests };
}

export const USERS: Record<Role, User> = {
  admin: { id: 1, email: "admin@example.org", full_name: "Ada Admin", role: "admin" },
  lab_scientist: { id: 2, email: "lab@example.org", full_name: "Lola Lab", role: "lab_scientist" },
  clinician: { id: 3, email: "doc@example.org", full_name: "Dayo Clinician", role: "clinician" },
};

/** Start already signed in, as a refreshed tab would. */
export function signedInAs(role: Role) {
  const expiresAt = new Date(Date.now() + 60 * 60 * 1000).toISOString();
  sessionStorage.setItem("biochem.session", JSON.stringify({ token: "t", expiresAt, user: USERS[role] }));
}

export function renderAt(path: string) {
  const queryClient = makeQueryClient();
  queryClient.setDefaultOptions({ queries: { retry: false, staleTime: 0 } });
  const view = render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <AnnouncerProvider>
          <MemoryRouter initialEntries={[path]}>
            <AppRoutes />
          </MemoryRouter>
        </AnnouncerProvider>
      </AuthProvider>
    </QueryClientProvider>,
  );
  return { ...view, queryClient };
}

export function flag(overrides: Partial<Flag> = {}): Flag {
  return {
    id: 1, flag_type: "range", category: "critical_high", severity: "critical",
    reason: "Potassium 6.9 mmol/L is above the critical limit 6.5 mmol/L.",
    evidence: { low: "3.5", high: "5.1", critical_low: "2.5", critical_high: "6.5", certain: true },
    source: "Roche Cobas ISE serum insert; RCPath 2017", status: "open", reviewed_by: null, reviewed_by_name: null, reviewed_at: null,
    review_note: null, created_at: "2026-10-01T09:05:00+01:00", result_id: 10, report_id: 20, patient_id: 30,
    patient_ref: "PT-0201", biomarker_code: "K", biomarker_name: "Potassium", value: "6.9", comparator: "=",
    unit: "mmol/L", collected_at: "2026-10-01T09:00:00+01:00",
    ...overrides,
  };
}

export const POTASSIUM: Biomarker = { id: 5, code: "K", name: "Potassium", panel: "electrolytes", canonical_unit: "mmol/L", display_order: 2 };
export const ALT: Biomarker = { id: 1, code: "ALT", name: "ALT", panel: "liver", canonical_unit: "U/L", display_order: 1 };

export function patient(overrides: Partial<Patient> = {}): Patient {
  return {
    id: 30, anon_ref: "PT-0201", sex: "M", date_of_birth: null, age_at_last_report: 54,
    last_collected_at: "2026-10-01T09:00:00+01:00", report_count: 2, open_flag_count: 1,
    ...overrides,
  };
}

export function result(overrides: Partial<Result> = {}): Result {
  return {
    id: 10, report_id: 20, collected_at: "2026-10-01T09:00:00+01:00", biomarker: POTASSIUM,
    value: "6.9", comparator: "=", unit: "mmol/L", raw_name: "K+", raw_value: "6.9", raw_unit: "mmol/L",
    conversion: { from_unit: "mmol/L", measured_as: "potassium", multiplier: "1", offset: "0", source: "Same unit" },
    printed_range_text: "3.5-5.0", range_status: "critical_high", range_status_certain: true,
    range_used: { id: 7, band: "adults", low: "3.5", high: "5.1", high_is_cutoff: false, critical_low: "2.5",
                  critical_high: "6.5", source: "Roche Cobas ISE serum insert; RCPath 2017", as_printed: null },
    ...overrides,
  };
}

export function insight(overrides: Partial<Insight> = {}): Insight {
  return {
    id: 40, rule_code: "D1", rule_name: "Hepatocellular pattern", review_basis: "expert",
    message: "ALT and AST are both above range. This may suggest hepatocellular involvement.",
    evidence: {}, source: "EASL 2017 guideline", disclaimer: "Decision support. Not a diagnosis.", status: "open",
    reviewed_by: null, reviewed_by_name: null, reviewed_at: null, review_note: null, created_at: "2026-10-01T09:05:00+01:00",
    report_id: 20, patient_id: 30, patient_ref: "PT-0201", collected_at: "2026-10-01T09:00:00+01:00",
    ...overrides,
  };
}
