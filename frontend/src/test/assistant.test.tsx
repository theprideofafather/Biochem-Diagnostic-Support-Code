// The AI assistant on a patient's record (D-144): closed until asked for, labelled as an AI
// suggestion, showing what was sent, and continuing a conversation with follow-up questions.

import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Conversation } from "../api/types";
import { fakeApi, flag, insight, patient, renderAt, result, signedInAs, type Handler } from "./render";

afterEach(() => vi.unstubAllGlobals());

const summary = { patient: patient(), latest_results: [result()], open_flags: [flag()], open_insights: [insight()] };
const series = { patient_id: 30, biomarker: result().biomarker, points: [{ result: result(), flags: [] }] };

function conversation(overrides: Partial<Conversation> = {}): Conversation {
  return {
    id: 7, patient_id: 30, started_by_name: "Dayo Clinician", can_ask: true, model: "gemini-test-flash",
    context: "Patient: female, 54 years old at the latest report.\n\nDay 0:\n- Potassium: 6.8 mmol/L, critically high",
    label: "AI suggestion. Not a diagnosis.", created_at: "2026-11-10T10:00:00+01:00",
    messages: [
      { id: 1, speaker: "clinician", text: "Which conditions should be considered?", created_at: "2026-11-10T10:00:00+01:00" },
      { id: 2, speaker: "assistant", text: "**Hyperkalaemia**, possibly from [renal impairment](https://example.org).", created_at: "2026-11-10T10:00:05+01:00" },
    ],
    ...overrides,
  };
}

function patientApi(extra: Record<string, Handler>) {
  return fakeApi({
    "GET /patients/30/summary": () => ({ body: summary }),
    "GET /patients/30/reports": () => ({ body: [] }),
    "GET /patients/30/series(\\?.*)?": () => ({ body: series }),
    ...extra,
  });
}

async function openAssistant() {
  await userEvent.click(await screen.findByRole("button", { name: "Ask the AI assistant" }));
  return within(screen.getByRole("region", { name: "AI assistant" }));
}

describe("AI assistant", () => {
  it("stays closed, and sends nothing, until asked for", async () => {
    signedInAs("clinician");
    const api = patientApi({});
    renderAt("/patients/30");

    expect(await screen.findByRole("button", { name: "Ask the AI assistant" })).toBeInTheDocument();
    expect(api.requests.some((r) => r.path.includes("assistant"))).toBe(false);
  });

  it("says plainly when it is not set up", async () => {
    signedInAs("clinician");
    patientApi({
      "GET /assistant/status": () => ({ body: { available: false, model: null } }),
      "GET /patients/30/assistant/conversations": () => ({ body: [] }),
    });
    renderAt("/patients/30");

    const panel = await openAssistant();

    expect(await panel.findByText("The AI assistant is not set up")).toBeInTheDocument();
    expect(panel.queryByRole("button", { name: "Suggest possible conditions" })).not.toBeInTheDocument();
  });

  it("starts a conversation and shows the answer as a labelled AI suggestion, with what was sent", async () => {
    signedInAs("clinician");
    let started = false;
    const api = patientApi({
      "GET /assistant/status": () => ({ body: { available: true, model: "gemini-test-flash" } }),
      "GET /patients/30/assistant/conversations": () => ({ body: started ? [conversation()] : [] }),
      "POST /patients/30/assistant/conversations": () => {
        started = true;
        return { status: 201, body: conversation() };
      },
    });
    renderAt("/patients/30");
    const panel = await openAssistant();

    await userEvent.click(await panel.findByRole("button", { name: "Suggest possible conditions" }));

    expect(await panel.findByText("AI suggestion. Not a diagnosis.")).toBeInTheDocument();
    expect(panel.getByText("Hyperkalaemia")).toBeInTheDocument();
    expect(panel.queryByRole("link", { name: "renal impairment" })).not.toBeInTheDocument();  // never a link
    expect(panel.getByText(/Potassium: 6.8 mmol\/L, critically high/)).toBeInTheDocument();  // what was sent
    expect(api.requests.filter((r) => r.method === "POST")).toHaveLength(1);
  });

  it("asks a follow-up question in the same conversation", async () => {
    signedInAs("clinician");
    let asked = false;
    const followUp = conversation({ messages: [...conversation().messages,
      { id: 3, speaker: "clinician", text: "Could it be a haemolysed sample?", created_at: "2026-11-10T10:01:00+01:00" },
      { id: 4, speaker: "assistant", text: "Yes, haemolysis can raise potassium falsely.", created_at: "2026-11-10T10:01:04+01:00" }] });
    const api = patientApi({
      "GET /assistant/status": () => ({ body: { available: true, model: "gemini-test-flash" } }),
      "GET /patients/30/assistant/conversations": () => ({ body: [asked ? followUp : conversation()] }),
      "POST /assistant/conversations/7/messages": () => {
        asked = true;
        return { body: followUp };
      },
    });
    renderAt("/patients/30");
    const panel = await openAssistant();

    await userEvent.type(await panel.findByLabelText("Ask a follow-up question"), "Could it be a haemolysed sample?");
    await userEvent.click(panel.getByRole("button", { name: "Ask" }));

    expect(await panel.findByText("Yes, haemolysis can raise potassium falsely.")).toBeInTheDocument();
    expect(api.requests.find((r) => r.method === "POST")?.body).toEqual({ question: "Could it be a haemolysed sample?" });
  });

  it("shows the question at once, and that the AI is answering, while the answer is awaited (D-151)", async () => {
    signedInAs("clinician");
    patientApi({
      "GET /assistant/status": () => ({ body: { available: true, model: "gemini-test-flash" } }),
      "GET /patients/30/assistant/conversations": () => ({ body: [conversation()] }),
    });
    const answered = globalThis.fetch;  // the follow-up never comes back: the wait is what is shown
    vi.stubGlobal("fetch", (url: string, init: RequestInit = {}) =>
      init.method === "POST" ? new Promise<Response>(() => {}) : answered(url, init));
    renderAt("/patients/30");
    const panel = await openAssistant();

    await userEvent.type(await panel.findByLabelText("Ask a follow-up question"), "Could it be a haemolysed sample?");
    await userEvent.click(panel.getByRole("button", { name: "Ask" }));

    expect(await panel.findByRole("progressbar", { name: "The AI is answering" })).toBeInTheDocument();
    expect(panel.getAllByText("Could it be a haemolysed sample?").some((node) => node.closest("li"))).toBe(true);
    expect(panel.getByRole("button", { name: "The AI is answering…" })).toBeDisabled();
  });

  it("shows another person's conversation without a way to continue it", async () => {
    signedInAs("lab_scientist");
    patientApi({
      "GET /assistant/status": () => ({ body: { available: true, model: "gemini-test-flash" } }),
      "GET /patients/30/assistant/conversations": () => ({ body: [conversation({ can_ask: false })] }),
    });
    renderAt("/patients/30");
    const panel = await openAssistant();

    expect(await panel.findByText("Hyperkalaemia")).toBeInTheDocument();
    expect(panel.queryByLabelText("Ask a follow-up question")).not.toBeInTheDocument();
    expect(panel.getByRole("button", { name: "Start a new conversation" })).toBeInTheDocument();
  });

  it("explains a failed call", async () => {
    signedInAs("clinician");
    patientApi({
      "GET /assistant/status": () => ({ body: { available: true, model: "gemini-test-flash" } }),
      "GET /patients/30/assistant/conversations": () => ({ body: [] }),
      "POST /patients/30/assistant/conversations": () => ({ status: 502, body: { error: {
        code: "assistant_failed", message: "The AI service could not be reached. Check the internet connection." } } }),
    });
    renderAt("/patients/30");
    const panel = await openAssistant();

    await userEvent.click(await panel.findByRole("button", { name: "Suggest possible conditions" }));

    expect(await panel.findByRole("alert")).toHaveTextContent("could not be reached");
  });
});
