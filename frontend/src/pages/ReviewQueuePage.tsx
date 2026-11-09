// The review queue (WIREFRAMES §6, FR-DSH-7, FR-NRM-7): records that need a person, each exactly as
// read, with the reason. A record that could be critical, read any way it allows, comes first and
// says why (D-078); the rest oldest first. Rejecting one asks first and records who did it; the fix
// is to correct the source file and upload it again (Q11). The same dialog can reject every record
// waiting with exactly the same reason in one step, saying how many and how many could be critical
// (D-107). Out-of-scope and duplicate records never appear here (D-013, D-038).

import { useId, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError } from "../api/client";
import type { Page, SetAsideRecord } from "../api/types";
import { useAnnounce } from "../components/Announcer";
import { Modal } from "../components/Modal";
import { Pager, useOffset } from "../components/Pager";
import { RawLine, whereFound } from "../components/RawLine";
import { StatusTag } from "../components/StatusTag";
import { Empty, ErrorMessage, Loading } from "../components/States";

const PAGE_SIZE = 50;
const POSSIBLE_CRITICAL = { label: "Possible critical", symbol: "!!", tone: "critical" as const };

export function ReviewQueuePage() {
  const [offset, goTo] = useOffset();
  const [rejecting, setRejecting] = useState<SetAsideRecord | null>(null);
  const queue = useQuery({
    queryKey: ["quarantine", offset],
    queryFn: ({ signal }) => api<Page<SetAsideRecord>>(`/quarantine?limit=${PAGE_SIZE}&offset=${offset}`, { signal }),
    placeholderData: keepPreviousData,
  });

  // The dialog shows the record as the queue last gave it, so its counts are fresh after a refetch.
  // If a refetch no longer has it on this page (rejected by someone else, or moved to another page),
  // its counts can't be trusted, so the dialog says so instead of offering to reject (R46-02).
  const fresh = rejecting && queue.data?.items.find((r) => r.id === rejecting.id);
  const moved = rejecting !== null && !fresh && queue.isSuccess && !queue.isFetching && !queue.isPlaceholderData;
  const total = queue.data?.total ?? 0;
  return (
    <>
      <h1 className="text-3xl font-bold tracking-tight">Review queue</h1>
      <p className="mt-1 text-muted" aria-live="polite">
        {queue.data ? `${total} ${total === 1 ? "record needs" : "records need"} review: possible criticals first, then oldest first` : " "}
      </p>
      <p className="mt-2 max-w-[72ch] text-sm text-muted">
        These records were not stored. Correct them in the source file and upload it again, then reject the
        record here. An unknown test name that keeps coming back can be added as an alias by an admin.
      </p>

      <div className="mt-6">
        {queue.isPending && <Loading label="Loading the review queue" />}
        {queue.isError && <ErrorMessage error={queue.error} retry={() => queue.refetch()} />}
        {queue.data && !queue.data.items.length && <Empty title="Nothing needs review" />}
        {queue.data && queue.data.items.length > 0 && (
          <ul className="overflow-hidden surface">
            {queue.data.items.map((record) => (
              <li key={record.id} className={`grid gap-x-6 gap-y-2 border-b border-rule px-4 py-4 last:border-b-0 sm:px-5 lg:grid-cols-[minmax(0,1fr)_auto] ${record.critical_reason ? "bg-critical-wash/35" : ""}`}>
                <div className="min-w-0">
                  {record.critical_reason && <StatusTag look={POSSIBLE_CRITICAL} className="mb-1.5" />}
                  <p className="font-bold">{record.filename}</p>
                  <RawLine record={record.raw_record} />
                  <p className="mt-1.5 max-w-[72ch]"><span className="font-semibold">Reason: </span>{record.reason}</p>
                  {record.critical_reason && (
                    <p className="mt-1 max-w-[72ch]"><span className="font-semibold">Could be critical: </span>{record.critical_reason}</p>
                  )}
                </div>
                <div className="lg:text-right">
                  <button type="button" onClick={() => setRejecting(record)}
                          aria-label={`Reject ${whereFound(record.raw_record)} of ${record.filename}`}
                          className="min-h-10 rounded-control border border-critical px-3 text-sm font-bold text-critical hover:bg-critical-wash">
                    Reject
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
        {queue.data && <Pager label="Pages of the review queue" offset={offset} total={total} pageSize={PAGE_SIZE} goTo={goTo} />}
      </div>

      <RejectDialog record={fresh ?? rejecting} moved={moved} onClose={() => setRejecting(null)} />
    </>
  );
}

function RejectDialog({ record, moved, onClose }: { record: SetAsideRecord | null; moved: boolean; onClose: () => void }) {
  const titleId = useId();
  const reasonId = useId();
  const criticalId = useId();
  const queryClient = useQueryClient();
  const announce = useAnnounce();
  const [all, setAll] = useState(false);
  const sameReason = record?.same_reason_count ?? 1;
  const others = sameReason - 1;
  const critical = record?.same_reason_critical ?? 0;
  const rejectAll = all && others > 0 && !moved;
  const reject = useMutation({
    mutationFn: () => rejectAll
      ? api(`/quarantine/${record?.id}/reject-same-reason`, { method: "POST", json: { expected: sameReason, last_id: record?.same_reason_last_id } })
      : api<SetAsideRecord>(`/quarantine/${record?.id}/reject`, { method: "POST" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["quarantine"] });
      announce(rejectAll ? `${sameReason} records rejected` : "Record rejected");
      close();
    },
    onError: (error) => {
      if (error instanceof ApiError && ["already_resolved", "queue_changed"].includes(error.code)) {
        queryClient.invalidateQueries({ queryKey: ["quarantine"] });
      }
    },
  });

  function close() {
    reject.reset();
    setAll(false);
    onClose();
  }

  return (
    <Modal open={record !== null} onClose={close} titleId={titleId}>
      {record && (
        <div className="p-6">
          <h2 id={titleId} className="text-lg font-bold">Reject this record?</h2>
          <p className="mt-2 text-muted">
            {whereFound(record.raw_record)} of <span className="font-semibold text-ink">{record.filename}</span> leaves
            the queue, marked as rejected by you. It is not stored as a result: to keep it, correct the file and upload
            it again.
          </p>
          {moved && (
            <p className="mt-3 rounded-control border-l-4 border-edge bg-mist px-3 py-2 text-sm font-semibold">
              This record is no longer on this page of the queue, so what is shown here may be out of date.
              Close this and find it in the queue again.
            </p>
          )}
          {!moved && others > 0 && (
            <div className="mt-4 rounded-control border border-rule px-3 py-3">
              <label className="flex items-start gap-3 font-semibold">
                <input type="checkbox" checked={all} onChange={(e) => { setAll(e.target.checked); reject.reset(); }}
                       aria-describedby={critical > 0 ? `${reasonId} ${criticalId}` : reasonId}
                       className="mt-0.5 size-5 shrink-0 accent-methylene" />
                Also reject the {others} other {others === 1 ? "record" : "records"} waiting with the same reason
              </label>
              <p id={reasonId} className="mt-1.5 pl-8 text-sm text-muted">“{record.reason}”</p>
              {critical > 0 && (
                <p id={criticalId} className="mt-1.5 pl-8 text-sm font-semibold text-critical">
                  {critical} of these {sameReason} records could be critical.
                </p>
              )}
            </div>
          )}
          {reject.isError && (
            <p role="alert" className="mt-3 rounded-control border-l-4 border-critical bg-critical-wash px-3 py-2 text-sm font-semibold text-critical">
              {reject.error instanceof ApiError ? reject.error.message : "The record could not be rejected."}
            </p>
          )}
          <div className="mt-6 flex flex-wrap justify-end gap-3">
            <button type="button" onClick={close} autoFocus
                    className="min-h-11 rounded-control border border-edge px-4 font-semibold hover:bg-mist">
              Cancel
            </button>
            {!moved && (
              <button type="button" disabled={reject.isPending} onClick={() => reject.mutate()}
                      className="min-h-11 rounded-control bg-critical px-4 font-bold text-paper disabled:opacity-70">
                {reject.isPending ? "Rejecting…" : rejectAll ? `Reject ${sameReason} records` : "Reject record"}
              </button>
            )}
          </div>
        </div>
      )}
    </Modal>
  );
}
