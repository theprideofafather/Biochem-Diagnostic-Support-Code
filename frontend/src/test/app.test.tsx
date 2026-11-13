// Signing in and out, what each role is shown, and the flag queue.

import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, flag, renderAt, signedInAs, USERS } from "./render";

afterEach(() => vi.unstubAllGlobals());

const page = (items: unknown[]) => ({ body: { items, total: items.length, limit: 50, offset: 0 } });

describe("signing in", () => {
  it("shows one message for a wrong email or password", async () => {
    fakeApi({ "POST /auth/login": () => ({ status: 401, body: { error: { code: "login_failed", message: "Email or password is incorrect." } } }) });
    renderAt("/login");

    await userEvent.type(screen.getByLabelText("Email"), "doc@example.org");
    await userEvent.type(screen.getByLabelText("Password"), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Email or password is incorrect.");
  });

  it("says how long to wait after too many failed sign-ins (D-083)", async () => {
    const message = "Too many failed sign-ins for this email. Try again in 12 minutes.";
    fakeApi({ "POST /auth/login": () => ({ status: 429, body: { error: { code: "too_many_attempts", message } } }) });
    renderAt("/login");

    await userEvent.type(screen.getByLabelText("Email"), "doc@example.org");
    await userEvent.type(screen.getByLabelText("Password"), "a long test password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(message);
  });

  it("takes a clinician to the flag queue", async () => {
    fakeApi({
      "POST /auth/login": () => ({ body: { access_token: "t", token_type: "bearer", expires_at: new Date(Date.now() + 3.6e6).toISOString(), user: USERS.clinician } }),
      "GET /flags\\?.*": () => page([]),
    });
    renderAt("/login");

    await userEvent.type(screen.getByLabelText("Email"), "doc@example.org");
    await userEvent.type(screen.getByLabelText("Password"), "a long password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("heading", { name: "Flag queue" })).toBeInTheDocument();
  });

  it("explains when a session has ended and asks to sign in again", async () => {
    signedInAs("clinician");
    fakeApi({ "GET /flags\\?.*": () => ({ status: 401, body: { error: { code: "not_authenticated", message: "Sign in again." } } }) });
    renderAt("/");

    expect(await screen.findByText("Your session ended. Sign in again to carry on.")).toBeInTheDocument();
  });
});

describe("signing out", () => {
  it("forgets everything fetched, so the next user of this browser never sees it", async () => {
    signedInAs("clinician");
    fakeApi({ "GET /flags\\?.*": () => page([flag()]) });
    const { queryClient } = renderAt("/");
    await screen.findByText("Critical high");
    expect(queryClient.getQueryCache().getAll()).not.toHaveLength(0);

    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
    expect(sessionStorage.getItem("biochem.session")).toBeNull();
  });
});

describe("what each role sees", () => {
  it("shows a clinician the clinical screens only", async () => {
    signedInAs("clinician");
    fakeApi({ "GET /flags\\?.*": () => page([]) });
    renderAt("/");

    const nav = within(await screen.findByRole("navigation", { name: "Main" }));
    expect(nav.getAllByRole("link").map((l) => l.textContent)).toEqual(["Flag queue", "Patients", "User guide"]);
  });

  it("sends a clinician away from the upload page", async () => {
    signedInAs("clinician");
    fakeApi({ "GET /flags\\?.*": () => page([]) });
    renderAt("/upload");

    expect(await screen.findByRole("heading", { name: "Flag queue" })).toBeInTheDocument();
  });

  it("never shows an admin the flag queue", async () => {
    signedInAs("admin");
    const api = fakeApi({ "GET /users\\?.*": () => page([]) });
    renderAt("/");

    expect(await screen.findByRole("heading", { name: "Users" })).toBeInTheDocument();
    // no request for patient data of any kind (Q9)
    expect(api.requests.filter((r) => /^\/(flags|patients|reports|quarantine|uploads)/.test(r.path))).toEqual([]);
  });
});

describe("flag queue", () => {
  it("puts critical flags first, under their own heading, with value, reason and source", async () => {
    signedInAs("clinician");
    fakeApi({
      "GET /flags\\?.*": () => page([
        flag(),
        flag({ id: 2, category: "high", severity: "abnormal", biomarker_name: "ALT", value: "88", unit: "U/L",
               evidence: { low: "0", high: "33" }, reason: "ALT 88 U/L is above the reference range." }),
      ]),
    });
    renderAt("/");

    const headings = await screen.findAllByRole("heading", { level: 2 });
    expect(headings.map((h) => h.textContent)).toEqual(["Critical1", "Abnormal1"]);
    const critical = within(screen.getByRole("region", { name: /Critical/ }));
    expect(critical.getByText("Critical high")).toBeInTheDocument();
    expect(critical.getByText("6.9")).toBeInTheDocument();
    expect(critical.getByText(/above the critical limit/)).toBeInTheDocument();
    expect(critical.getByText(/RCPath 2017/)).toBeInTheDocument();
  });

  it("asks the API for the filters chosen", async () => {
    signedInAs("clinician");
    const api = fakeApi({ "GET /flags\\?.*": () => page([]) });
    renderAt("/");

    await userEvent.selectOptions(await screen.findByLabelText("Severity"), "critical");

    await waitFor(() => expect(api.requests.at(-1)?.path).toContain("severity=critical"));
    expect(await screen.findByText("No flags match these filters")).toBeInTheDocument();
  });

  it("acknowledges a flag with a note and says so", async () => {
    signedInAs("lab_scientist");
    let acknowledged = false;
    const api = fakeApi({
      "GET /flags\\?.*": () => page(acknowledged ? [] : [flag()]),
      "POST /flags/1/acknowledge": () => {
        acknowledged = true;
        return { body: flag({ status: "acknowledged" }) };
      },
    });
    renderAt("/");

    await userEvent.click(await screen.findByRole("button", { name: /Acknowledge Potassium flag for PT-0201/ }));
    const dialog = within(screen.getByRole("dialog", { name: "Acknowledge this flag" }));
    await userEvent.type(dialog.getByLabelText(/Note/), "Phoned the ward at 09:20");
    await userEvent.click(dialog.getByRole("button", { name: "Acknowledge flag" }));

    expect(await screen.findByText("Flag acknowledged")).toBeInTheDocument();
    expect(api.requests.find((r) => r.method === "POST")?.body).toEqual({ note: "Phoned the ward at 09:20" });
    expect(await screen.findByText("No open flags")).toBeInTheDocument();
  });

  it("shows who acknowledged a flag, not only when", async () => {
    signedInAs("clinician");
    fakeApi({ "GET /flags\?.*": () => page([flag({
      status: "acknowledged", reviewed_by: 2, reviewed_by_name: "Ada Okafor",
      reviewed_at: "2026-10-01T10:15:00+01:00", review_note: "Phoned the ward.",
    })]) });
    renderAt("/");

    const by = await screen.findByText("Ada Okafor");
    const line = by.closest("p");
    expect(line).toHaveTextContent(/^Acknowledged by Ada Okafor on .*10:15/);
    // A line of its own, not in the patient column, so it can't widen it and squeeze the strip (D-116).
    expect(screen.getByRole("link", { name: "PT-0201" }).closest("div")).not.toContainElement(line);
    expect(line?.parentElement?.tagName).toBe("LI");
    expect(screen.queryByRole("button", { name: /^Acknowledge / })).not.toBeInTheDocument();
  });
});
