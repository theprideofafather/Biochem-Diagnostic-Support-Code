// Upload (WIREFRAMES §5, FR-ING, FR-DSH-6): send one file, see what became of every record, and
// look back over recent uploads. A native file input does the work, so the keyboard and screen
// readers get it for free; dropping a file on the area only fills that same input.

import { useId, useRef, useState, type DragEvent, type FormEvent } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";

import { api, ApiError } from "../api/client";
import type { Page, SetAsideKind, SetAsideRecord, Upload } from "../api/types";
import { useAnnounce } from "../components/Announcer";
import { Pager, useOffset } from "../components/Pager";
import { RawLine } from "../components/RawLine";
import { Empty, ErrorMessage, Loading } from "../components/States";
import { formatDateTime } from "../lib/format";

const PAGE_SIZE = 20;

export const LAYOUT_NAME: Record<string, string> = {
  L1: "CSV, one row per result",
  L2: "CSV, one row per report",
  L3: "PDF report",
  L4: "analyser slip, plain text",
};

const STATUS_WORD: Record<Upload["status"], { label: string; symbol: string }> = {
  parsed: { label: "Parsed", symbol: "✔" },
  partial: { label: "Partly parsed", symbol: "⚠" },
  failed: { label: "Failed", symbol: "✖" },
};

export function UploadPage() {
  const [params, setParams] = useSearchParams();
  const asked = Number(params.get("upload"));
  const shown = Number.isInteger(asked) && asked > 0 ? asked : null; // an edited address can't send 2.5 or -1 (R27-02)

  return (
    <>
      <h1 className="text-3xl font-bold tracking-tight">Upload a report</h1>
      <UploadForm onUploaded={(upload) => setParams({ upload: String(upload.id) })} />
      {/* Keyed, so a list opened for one upload never stays open for the next (R27-02). */}
      {shown && <UploadResult key={shown} uploadId={shown} />}
      <RecentUploads shown={shown} onShow={(id) => setParams((current) => {
        const next = new URLSearchParams(current); // keep the page of recent uploads (R27-02)
        next.set("upload", String(id));
        return next;
      })} />
    </>
  );
}

function UploadForm({ onUploaded }: { onUploaded: (upload: Upload) => void }) {
  const inputId = useId();
  const hintId = useId();
  const errorId = useId();
  const input = useRef<HTMLInputElement>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const queryClient = useQueryClient();
  const announce = useAnnounce();
  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return api<Upload>("/uploads", { method: "POST", form });
    },
    onSuccess: (saved) => {
      // New results can change every clinical list, not only this page's.
      ["uploads", "quarantine", "flags", "patients", "patient"].forEach((key) => queryClient.invalidateQueries({ queryKey: [key] }));
      announce(`${saved.filename} uploaded: ${STATUS_WORD[saved.status].label.toLowerCase()}`);
      if (input.current) input.current.value = "";
      onUploaded(saved);
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (upload.isPending) return;
    const file = input.current?.files?.[0];
    if (!file) {
      setProblem("Choose a file to upload.");
      input.current?.focus();
      return;
    }
    upload.mutate(file);
  }

  function drop(event: DragEvent<HTMLFormElement>) {
    event.preventDefault();
    setDragging(false);
    // While a file is being sent, a new one would clear the form under it (Gemini review 27, R27-03).
    if (upload.isPending || !input.current || !event.dataTransfer.files.length) return;
    if (event.dataTransfer.files.length > 1) {
      setProblem("Drop one file at a time."); // only one would be sent; never drop the rest silently
      return;
    }
    input.current.files = event.dataTransfer.files; // the native input holds the file, as if browsed
    setProblem(null);
    upload.reset();
  }

  const refusal = upload.error instanceof ApiError ? upload.error.message : upload.error && "The file could not be uploaded.";
  return (
    <form onSubmit={submit} onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)} onDrop={drop} aria-busy={upload.isPending}
          className={`mt-4 rounded-panel border-2 border-dashed p-5 sm:p-6 ${dragging ? "border-methylene bg-methylene-wash" : "border-edge bg-paper"}`}>
      <label htmlFor={inputId} className="block text-lg font-semibold">Choose or drop a file</label>
      <p id={hintId} className="mt-1 text-muted">
        A CSV file (layout L1, one row per result, or L2, one row per report), a PDF report (L3) or an
        analyser slip saved as plain text (L4), up to 5 MB. Scanned PDFs can't be read.
      </p>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <input ref={input} id={inputId} name="file" type="file" accept=".csv,text/csv,.pdf,application/pdf,.txt,text/plain"
               aria-describedby={`${hintId}${problem ? ` ${errorId}` : ""}`} aria-invalid={problem ? true : undefined}
               disabled={upload.isPending} onChange={() => { setProblem(null); upload.reset(); }}
               className="max-w-full text-sm file:mr-3 file:min-h-10 file:cursor-pointer file:rounded-control file:border file:border-methylene file:bg-paper file:px-3 file:font-semibold file:text-methylene-deep hover:file:bg-mist" />
        <button type="submit" disabled={upload.isPending}
                className="min-h-10 rounded-control bg-methylene px-4 font-bold text-paper hover:bg-methylene-deep disabled:opacity-70">
          {upload.isPending ? "Parsing…" : "Upload file"}
        </button>
      </div>
      <div aria-live="polite">
        {problem && <p id={errorId} className="mt-3 font-semibold text-critical">{problem}</p>}
      </div>
      {refusal && (
        <p role="alert" className="mt-3 rounded-control border-l-4 border-critical bg-critical-wash px-3 py-2 font-semibold text-critical">
          {refusal} Nothing was saved.
        </p>
      )}
    </form>
  );
}

function UploadResult({ uploadId }: { uploadId: number }) {
  const upload = useQuery({
    queryKey: ["uploads", uploadId],
    queryFn: ({ signal }) => api<Upload>(`/uploads/${uploadId}`, { signal }),
  });
  const [listing, setListing] = useState<SetAsideKind | null>(null);

  if (upload.isPending) return <Loading label="Loading the upload" />;
  if (upload.isError) return <ErrorMessage error={upload.error} retry={() => upload.refetch()} />;
  const u = upload.data;
  const status = STATUS_WORD[u.status];
  const layout = u.layout?.toUpperCase();
  return (
    <section aria-labelledby="upload-result" className="mt-6 surface p-5 sm:p-6">
      <h2 id="upload-result" className="text-lg font-bold">{u.filename}</h2>
      <p className="mt-1 text-muted">
        Uploaded <time dateTime={u.uploaded_at}>{formatDateTime(u.uploaded_at)}</time>
        {layout && <> · layout {layout}{LAYOUT_NAME[layout] && ` (${LAYOUT_NAME[layout]})`}</>}
      </p>
      <p className="mt-3 font-semibold"><span aria-hidden="true">{status.symbol} </span>{status.label}</p>
      {u.status === "failed" ? (
        <p className="mt-1">{u.error}</p>
      ) : (
        <>
          <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Count label="Accepted" value={u.accepted_count} />
            <Count label="Need review" value={u.quarantined_count} />
            <Count label="Out of scope" value={u.out_of_scope_count} />
            <Count label="Duplicate copies" value={u.duplicate_count} />
          </dl>
          <div className="mt-4 flex flex-wrap gap-x-5 gap-y-2">
            {u.quarantined_count > 0 && (
              <Link to="/review" className="font-bold text-methylene-deep underline underline-offset-2">
                Go to the review queue
              </Link>
            )}
            {u.out_of_scope_count > 0 && (
              <ShowButton open={listing === "out_of_scope"} onClick={() => setListing(listing === "out_of_scope" ? null : "out_of_scope")}>
                out-of-scope records
              </ShowButton>
            )}
            {u.duplicate_count > 0 && (
              <ShowButton open={listing === "duplicate"} onClick={() => setListing(listing === "duplicate" ? null : "duplicate")}>
                duplicate copies
              </ShowButton>
            )}
          </div>
          {listing && <SetAsideList uploadId={u.id} kind={listing} />}
        </>
      )}
    </section>
  );
}

function Count({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-control bg-bench px-3 py-2">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="text-xl font-bold tabular">{value}</dd>
    </div>
  );
}

function ShowButton({ open, onClick, children }: { open: boolean; onClick: () => void; children: string }) {
  return (
    <button type="button" aria-expanded={open} onClick={onClick}
            className="font-bold text-methylene-deep underline underline-offset-2">
      {open ? "Hide" : "Show"} {children}
    </button>
  );
}

/** One upload's records of one kind, each exactly as read, with why it was set aside (D-013). */
function SetAsideList({ uploadId, kind }: { uploadId: number; kind: SetAsideKind }) {
  const records = useQuery({
    queryKey: ["uploads", uploadId, "records", kind],
    queryFn: ({ signal }) => api<Page<SetAsideRecord>>(`/uploads/${uploadId}/records?kind=${kind}&limit=200`, { signal }),
  });
  if (records.isPending) return <Loading label="Loading records" />;
  if (records.isError) return <ErrorMessage error={records.error} retry={() => records.refetch()} />;
  return (
    <ul className="mt-4 divide-y divide-rule border-t border-rule">
      {records.data.items.map((record) => (
        <li key={record.id} className="py-3">
          <RawLine record={record.raw_record} />
          <p className="mt-1 text-muted">{record.reason}</p>
        </li>
      ))}
      {records.data.total > records.data.items.length && (
        <li className="py-3 text-muted">Showing the first {records.data.items.length} of {records.data.total}.</li>
      )}
    </ul>
  );
}

function RecentUploads({ shown, onShow }: { shown: number | null; onShow: (id: number) => void }) {
  const [offset, goTo] = useOffset();
  const uploads = useQuery({
    queryKey: ["uploads", "list", offset],
    queryFn: ({ signal }) => api<Page<Upload>>(`/uploads?limit=${PAGE_SIZE}&offset=${offset}`, { signal }),
    placeholderData: keepPreviousData,
  });
  return (
    <section aria-labelledby="recent" className="mt-10">
      <h2 id="recent" className="mb-2 text-lg font-bold">Recent uploads</h2>
      {uploads.isPending && <Loading label="Loading uploads" />}
      {uploads.isError && <ErrorMessage error={uploads.error} retry={() => uploads.refetch()} />}
      {uploads.data && !uploads.data.items.length && <Empty title="No uploads yet" />}
      {uploads.data && uploads.data.items.length > 0 && (
        <ul className="overflow-hidden surface">
          {uploads.data.items.map((u) => {
            const status = STATUS_WORD[u.status];
            return (
              <li key={u.id} className={`flex flex-wrap items-center gap-x-6 gap-y-1 border-b border-rule px-4 py-3 last:border-b-0 sm:px-5 ${u.id === shown ? "bg-methylene-wash" : ""}`}>
                <button type="button" onClick={() => onShow(u.id)} aria-current={u.id === shown || undefined}
                        className="min-w-0 truncate text-left font-bold text-methylene-deep underline-offset-2 hover:underline">
                  {u.filename}
                </button>
                <span className="text-sm text-muted tabular"><time dateTime={u.uploaded_at}>{formatDateTime(u.uploaded_at)}</time></span>
                <span className="text-sm font-semibold"><span aria-hidden="true">{status.symbol} </span>{status.label}</span>
                <span className="ml-auto text-sm text-muted tabular">
                  {u.status === "failed" ? u.error
                    : `${u.accepted_count} accepted · ${u.quarantined_count} to review · ${u.out_of_scope_count} out of scope`}
                </span>
              </li>
            );
          })}
        </ul>
      )}
      {uploads.data && <Pager label="Pages of uploads" offset={offset} total={uploads.data.total} pageSize={PAGE_SIZE} goTo={goTo} />}
    </section>
  );
}
