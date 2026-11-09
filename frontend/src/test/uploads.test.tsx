// The upload screen and the review queue.

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SetAsideRecord, Upload } from "../api/types";
import { fakeApi, renderAt, signedInAs } from "./render";

afterEach(() => vi.unstubAllGlobals());

const page = (items: unknown[]) => ({ body: { items, total: items.length, limit: 50, offset: 0 } });
const csv = () => new File(["patient_ref,sex,dob,age,collected_at,test,value,unit,ref_range\n"], "lab_export_oct.csv", { type: "text/csv" });

function upload(overrides: Partial<Upload> = {}): Upload {
  return {
    id: 7, filename: "lab_export_oct.csv", format: "csv", layout: "L1", status: "partial", accepted_count: 142,
    quarantined_count: 3, out_of_scope_count: 11, duplicate_count: 0, error: null,
    uploaded_at: "2026-10-27T09:00:00+01:00", uploaded_by: 2, ...overrides,
  };
}

function record(overrides: Partial<SetAsideRecord> = {}): SetAsideRecord {
  return {
    id: 90, upload_id: 7, kind: "needs_review", reason: "Unknown test name “Creatinin”.", critical_reason: null, status: "pending",
    resolved_by: null, resolved_at: null, filename: "lab_export_oct.csv",
    raw_record: { source_row: 88, patient_ref: "PT-0013", sex: "M", dob: "", age: "47", collected_at: "2026-10-21",
                  test_name: "Creatinin", value: "98", unit: "µmol/L", printed_range: "" },
    ...overrides,
  };
}

describe("upload", () => {
  it("asks for a file instead of sending nothing", async () => {
    signedInAs("lab_scientist");
    const api = fakeApi({ "GET /uploads\\?.*": () => page([]) });
    renderAt("/upload");

    await userEvent.click(await screen.findByRole("button", { name: "Upload file" }));

    expect(screen.getByText("Choose a file to upload.")).toBeInTheDocument();
    expect(screen.getByLabelText("Choose or drop a file")).toHaveFocus();
    expect(api.requests.some((r) => r.method === "POST")).toBe(false);
  });

  it("sends the file and shows what became of every record", async () => {
    signedInAs("lab_scientist");
    const api = fakeApi({
      "GET /uploads\\?.*": () => page([upload()]),
      "POST /uploads": () => ({ status: 201, body: upload() }),
      "GET /uploads/7": () => ({ body: upload() }),
    });
    renderAt("/upload");

    await userEvent.upload(await screen.findByLabelText("Choose or drop a file"), csv());
    await userEvent.click(screen.getByRole("button", { name: "Upload file" }));

    const result = within(await screen.findByRole("region", { name: "lab_export_oct.csv" }));
    expect(result.getByText("Partly parsed")).toBeInTheDocument();
    expect(result.getByText(/layout L1 \(CSV, one row per result\)/)).toBeInTheDocument();
    expect(result.getByText("Need review").nextSibling).toHaveTextContent("3");
    expect(result.getByText("Out of scope").nextSibling).toHaveTextContent("11");
    expect(result.getByRole("link", { name: "Go to the review queue" })).toHaveAttribute("href", "/review");
    const sent = api.requests.find((r) => r.method === "POST")!.body as FormData;
    expect((sent.get("file") as File).name).toBe("lab_export_oct.csv");
    expect(await screen.findByText("lab_export_oct.csv uploaded: partly parsed")).toBeInTheDocument();
  });

  it("takes a PDF report and names its layout (D-070)", async () => {
    signedInAs("lab_scientist");
    const pdf = upload({ filename: "lmuth_report.pdf", format: "pdf", layout: "L3", status: "parsed", quarantined_count: 0 });
    const api = fakeApi({
      "GET /uploads\\?.*": () => page([pdf]),
      "POST /uploads": () => ({ status: 201, body: pdf }),
      "GET /uploads/7": () => ({ body: pdf }),
    });
    renderAt("/upload");
    const input = await screen.findByLabelText("Choose or drop a file");
    expect(input).toHaveAttribute("accept", expect.stringContaining(".pdf"));

    await userEvent.upload(input, new File(["%PDF-1.7"], "lmuth_report.pdf", { type: "application/pdf" }));
    await userEvent.click(screen.getByRole("button", { name: "Upload file" }));

    const result = within(await screen.findByRole("region", { name: "lmuth_report.pdf" }));
    expect(result.getByText(/layout L3 \(PDF report\)/)).toBeInTheDocument();
    expect(((api.requests.find((r) => r.method === "POST")!.body as FormData).get("file") as File).name).toBe("lmuth_report.pdf");
  });

  it("says why a file was refused, and that nothing was saved", async () => {
    signedInAs("lab_scientist");
    fakeApi({
      "GET /uploads\\?.*": () => page([]),
      "POST /uploads": () => ({ status: 409, body: { error: { code: "duplicate_file", message: "This exact file was already uploaded." } } }),
    });
    renderAt("/upload");

    await userEvent.upload(await screen.findByLabelText("Choose or drop a file"), csv());
    await userEvent.click(screen.getByRole("button", { name: "Upload file" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("This exact file was already uploaded. Nothing was saved.");
  });

  it("lists an upload's out-of-scope records with the reason for each", async () => {
    signedInAs("lab_scientist");
    const api = fakeApi({
      "GET /uploads\\?.*": () => page([upload()]),
      "GET /uploads/7": () => ({ body: upload() }),
      "GET /uploads/7/records\\?.*": () => page([record({ kind: "out_of_scope", reason: "Full blood count is outside this system's scope.",
                                                         raw_record: { ...record().raw_record, test_name: "Haemoglobin" } })]),
    });
    renderAt("/upload?upload=7");

    await userEvent.click(await screen.findByRole("button", { name: "Show out-of-scope records" }));

    expect(await screen.findByText("Full blood count is outside this system's scope.")).toBeInTheDocument();
    expect(screen.getByText("Haemoglobin")).toBeInTheDocument();
    expect(api.requests.at(-1)?.path).toContain("kind=out_of_scope");
  });

  it("closes the open list when another upload is shown, and keeps the page of uploads (R27-02)", async () => {
    signedInAs("lab_scientist");
    const other = upload({ id: 8, filename: "second.csv", out_of_scope_count: 0 });
    const api = fakeApi({
      "GET /uploads\\?.*": () => ({ body: { items: [upload(), other], total: 45, limit: 20, offset: 20 } }),
      "GET /uploads/7": () => ({ body: upload() }),
      "GET /uploads/8": () => ({ body: other }),
      "GET /uploads/7/records\\?.*": () => page([record({ kind: "out_of_scope" })]),
    });
    renderAt("/upload?upload=7&offset=20");

    await userEvent.click(await screen.findByRole("button", { name: "Show out-of-scope records" }));
    await screen.findByText("Unknown test name “Creatinin”.");
    await userEvent.click(screen.getByRole("button", { name: "second.csv" }));

    await screen.findByRole("region", { name: "second.csv" });
    expect(api.requests.some((r) => r.path.startsWith("/uploads/8/records"))).toBe(false);
    expect(api.requests.filter((r) => r.path.startsWith("/uploads?")).every((r) => r.path.includes("offset=20"))).toBe(true);
  });

  it("refuses several files dropped at once rather than send only the first (R27-03)", async () => {
    signedInAs("lab_scientist");
    const api = fakeApi({ "GET /uploads\\?.*": () => page([]) });
    renderAt("/upload");
    const input = await screen.findByLabelText("Choose or drop a file");

    fireEvent.drop(input.closest("form")!, { dataTransfer: { files: [csv(), csv()] } });

    expect(screen.getByText("Drop one file at a time.")).toBeInTheDocument();
    expect(api.requests.some((r) => r.method === "POST")).toBe(false);
  });
});

describe("review queue", () => {
  it("shows each record as it was in the file, and rejects one after asking", async () => {
    signedInAs("lab_scientist");
    let rejected = false;
    const api = fakeApi({
      "GET /quarantine\\?.*": () => page(rejected ? [] : [record()]),
      "POST /quarantine/90/reject": () => {
        rejected = true;
        return { body: record({ status: "rejected" }) };
      },
    });
    renderAt("/review");

    expect(await screen.findByText("Creatinin")).toBeInTheDocument();
    expect(screen.getByText("Row 88")).toBeInTheDocument();
    expect(screen.getByText("Unknown test name “Creatinin”.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reject Row 88 of lab_export_oct.csv" }));
    const dialog = within(screen.getByRole("dialog", { name: "Reject this record?" }));
    expect(api.requests.some((r) => r.method === "POST")).toBe(false); // nothing happens until confirmed
    await userEvent.click(dialog.getByRole("button", { name: "Reject record" }));

    expect(await screen.findByText("Record rejected")).toBeInTheDocument();
    expect(await screen.findByText("Nothing needs review")).toBeInTheDocument();
  });

  it("offers to reject every record with the same reason, and says how many could be critical (D-107)", async () => {
    signedInAs("lab_scientist");
    let rejected = false;
    const same = { reason: "Possibly BUN mislabelled as urea.", same_reason_count: 4, same_reason_critical: 2, same_reason_last_id: 97 };
    const api = fakeApi({
      "GET /quarantine\\?.*": () => page(rejected ? [] : [record(same), record({ ...same, id: 91, raw_record: { ...record().raw_record, source_row: 89 } })]),
      "POST /quarantine/90/reject-same-reason": () => {
        rejected = true;
        return { body: { rejected: 4 } };
      },
    });
    renderAt("/review");

    await userEvent.click(await screen.findByRole("button", { name: "Reject Row 88 of lab_export_oct.csv" }));
    const dialog = within(screen.getByRole("dialog", { name: "Reject this record?" }));
    const all = dialog.getByRole("checkbox", { name: "Also reject the 3 other records waiting with the same reason" });
    expect(all).not.toBeChecked(); // one record unless asked
    expect(dialog.getByText("2 of these 4 records could be critical.")).toBeInTheDocument();
    // Heard with the checkbox, not only by reading on past it (R46-02).
    expect(all).toHaveAccessibleDescription("“Possibly BUN mislabelled as urea.” 2 of these 4 records could be critical.");
    await userEvent.click(all);
    await userEvent.click(dialog.getByRole("button", { name: "Reject 4 records" }));

    expect(await screen.findByText("4 records rejected")).toBeInTheDocument();
    expect(api.requests.find((r) => r.method === "POST")).toEqual(expect.objectContaining({ body: { expected: 4, last_id: 97 } }));
    expect(await screen.findByText("Nothing needs review")).toBeInTheDocument();
  });

  it("offers no such choice when no other record has the same reason", async () => {
    signedInAs("lab_scientist");
    fakeApi({ "GET /quarantine\\?.*": () => page([record({ same_reason_count: 1, same_reason_critical: 0 })]) });
    renderAt("/review");

    await userEvent.click(await screen.findByRole("button", { name: "Reject Row 88 of lab_export_oct.csv" }));
    const dialog = within(screen.getByRole("dialog", { name: "Reject this record?" }));

    expect(dialog.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(dialog.getByRole("button", { name: "Reject record" })).toBeInTheDocument();
  });

  it("refreshes the count when the queue changed before rejecting by reason", async () => {
    signedInAs("lab_scientist");
    let count = 2;
    fakeApi({
      "GET /quarantine\\?.*": () => page([record({ same_reason_count: count, same_reason_critical: 0 })]),
      "POST /quarantine/90/reject-same-reason": () => {
        count = 3;
        return { status: 409, body: { error: { code: "queue_changed", message: "3 records now have this reason, not 2. Nothing was rejected; check the queue and try again." } } };
      },
    });
    renderAt("/review");

    await userEvent.click(await screen.findByRole("button", { name: "Reject Row 88 of lab_export_oct.csv" }));
    const dialog = within(screen.getByRole("dialog", { name: "Reject this record?" }));
    await userEvent.click(dialog.getByRole("checkbox"));
    await userEvent.click(dialog.getByRole("button", { name: "Reject 2 records" }));

    expect(await dialog.findByRole("alert")).toHaveTextContent("Nothing was rejected");
    expect(await dialog.findByRole("button", { name: "Reject 3 records" })).toBeInTheDocument();
  });

  it("offers no reject once the record has left this page, as its numbers may be stale (R46-02)", async () => {
    signedInAs("lab_scientist");
    let moved = false;
    const other = record({ id: 92, raw_record: { ...record().raw_record, source_row: 5 } });
    fakeApi({
      "GET /quarantine\\?.*": () => page(moved ? [other] : [record({ same_reason_count: 2, same_reason_critical: 0 }), other]),
      "POST /quarantine/90/reject-same-reason": () => {
        moved = true;
        return { status: 409, body: { error: { code: "queue_changed", message: "3 records now have this reason, not 2. Nothing was rejected; check the queue and try again." } } };
      },
    });
    renderAt("/review");

    await userEvent.click(await screen.findByRole("button", { name: "Reject Row 88 of lab_export_oct.csv" }));
    const dialog = within(screen.getByRole("dialog", { name: "Reject this record?" }));
    await userEvent.click(dialog.getByRole("checkbox"));
    await userEvent.click(dialog.getByRole("button", { name: "Reject 2 records" }));

    expect(await dialog.findByText(/no longer on this page of the queue/)).toBeInTheDocument();
    expect(dialog.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(dialog.queryByRole("button", { name: /^Reject/ })).not.toBeInTheDocument();
    expect(dialog.getByRole("button", { name: "Cancel" })).toBeInTheDocument();
  });

  it("marks a record that could be critical and says why (D-078)", async () => {
    signedInAs("lab_scientist");
    const urea = record({
      id: 91, reason: "Possibly BUN mislabelled as urea. Printed range: \"7-20\".",
      critical_reason: "Read as 100 mg/dL of urea nitrogen: Urea 35.7 mmol/L is at or above the critical high limit of 35 mmol/L (reference for adults).",
      raw_record: { ...record().raw_record, source_row: 3, test_name: "Urea", value: "100", unit: "mg/dL", printed_range: "7-20" },
    });
    fakeApi({ "GET /quarantine\\?.*": () => page([urea, record()]) });
    renderAt("/review");

    const [marked] = await screen.findAllByText("Possible critical");
    expect(screen.getAllByText("Possible critical")).toHaveLength(1);
    const item = within(marked!.closest("li")!);
    expect(item.getByText("Urea")).toBeInTheDocument();
    expect(item.getByText(/of urea nitrogen: Urea 35\.7 mmol\/L/)).toBeInTheDocument();
    expect(screen.getByText(/possible criticals first, then oldest first/)).toBeInTheDocument();
  });

  it("names the column of a wide-layout record on its reject button (R27-04)", async () => {
    signedInAs("lab_scientist");
    fakeApi({ "GET /quarantine\\?.*": () => page([record({ raw_record: { ...record().raw_record, source_row: 2, source_column: "ALT [U/L]" } })]) });
    renderAt("/review");

    expect(await screen.findByRole("button", { name: "Reject Row 2, column “ALT [U/L]” of lab_export_oct.csv" })).toBeInTheDocument();
  });

  it("steps back a page when the last record on the last page is rejected (R27-01)", async () => {
    signedInAs("lab_scientist");
    const api = fakeApi({
      "GET /quarantine\\?.*offset=50.*": () => ({ body: { items: [], total: 50, limit: 50, offset: 50 } }),
      "GET /quarantine\\?.*": () => ({ body: { items: [record()], total: 50, limit: 50, offset: 0 } }),
    });
    renderAt("/review?offset=50");

    expect(await screen.findByText("Creatinin")).toBeInTheDocument();
    await waitFor(() => expect(api.requests.at(-1)?.path).not.toContain("offset=50"));
  });

  it("is closed to clinicians", async () => {
    signedInAs("clinician");
    fakeApi({ "GET /flags\\?.*": () => page([]) });
    renderAt("/review");

    expect(await screen.findByRole("heading", { name: "Flag queue" })).toBeInTheDocument();
  });
});
