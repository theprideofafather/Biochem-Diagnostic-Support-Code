// Flags and comments as every clinical screen shows them: each with its reason and source, and a
// way to acknowledge it with an optional note (FR-DSH-8, AGENTS.md). Comments always carry the
// label "Decision support. Not a diagnosis." (FR-INS-4).

import { useId, useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";

import { api, ApiError } from "../api/client";
import type { Flag, Insight } from "../api/types";
import { useAnnounce } from "./Announcer";
import { IntervalStrip, limitsFrom, rangeCaption } from "./IntervalStrip";
import { Modal } from "./Modal";
import { StatusTag } from "./StatusTag";
import { flagLook, formatCollected, formatDateTime, shownValue } from "../lib/format";
import Chevron, { SUMMARY } from "./Chevron";

/** Where a list sits: the queue names the patient; the patient overview links each report;
 * a report's own page needs neither. */
export type ListContext = "queue" | "patient" | "report";

interface Acknowledging {
  kind: "flag" | "comment";
  path: string;
  summary: ReactNode;
}

export function FlagList({ flags, context }: { flags: Flag[]; context: ListContext }) {
  const [acknowledging, setAcknowledging] = useState<Acknowledging | null>(null);
  return (
    <>
      <ul className="overflow-hidden surface">
        {flags.map((flag) => (
          <FlagRow key={flag.id} flag={flag} context={context} onAcknowledge={() => setAcknowledging({
            kind: "flag", path: `/flags/${flag.id}/acknowledge`,
            summary: <><span className="font-semibold text-ink">{flag.biomarker_name} {shownValue(flag).text} {shownValue(flag).unit}</span> for {flag.patient_ref}.</>,
          })} />
        ))}
      </ul>
      <AcknowledgeDialog target={acknowledging} onClose={() => setAcknowledging(null)} />
    </>
  );
}

// Each row carries its severity on its left edge, so a run of critical rows reads as one block of
// colour down the list (D-096). The colour repeats the tag beside it; it never stands alone.
const SEVERITY_EDGE: Record<string, string> = {
  critical: "bg-critical-wash/40 shadow-[inset_4px_0_0_var(--color-critical)] hover:bg-critical-wash/60",
  abnormal: "shadow-[inset_4px_0_0_var(--color-abnormal)]",
  info: "shadow-[inset_4px_0_0_var(--color-info)]",
};

function FlagRow({ flag, context, onAcknowledge }: { flag: Flag; context: ListContext; onAcknowledge: () => void }) {
  const look = flagLook(flag.category, flag.severity, flag.answer != null);
  const shown = shownValue(flag);
  const limits = limitsFrom(flag.evidence);
  // A coded flag's limits are answer ranks, never shown (D-145, Gemini review 68, R68-01).
  const caption = flag.flag_type === "range" && flag.answer == null ? rangeCaption(limits, flag.unit) : null;
  // Four columns on wide screens, so the strips line up and the eye can run down them:
  // status | test and value | strip | patient and action. The reason spans the middle two. Who
  // acknowledged it goes on its own line below, so a long name never widens the last column and
  // squeezes the strip (D-116).
  return (
    <li className={`grid gap-x-6 gap-y-1.5 border-b border-rule px-4 py-4 last:border-b-0 hover:bg-mist sm:px-5 lg:grid-cols-[9.5rem_minmax(12rem,17rem)_minmax(0,1fr)_auto] ${SEVERITY_EDGE[flag.severity] ?? ""}`}>
      <div className="pt-0.5">
        <StatusTag look={look} />
      </div>
      <p className="min-w-0">
        <span className="block font-bold leading-snug">{flag.biomarker_name}</span>
        <span className={flag.answer != null ? "font-bold" : "text-xl font-bold tabular"}>{shown.text}</span>{" "}
        <span className="font-semibold text-muted">{shown.unit}</span>
      </p>
      <div className="lg:pt-1">
        {flag.flag_type === "range" && flag.answer == null && (
          <IntervalStrip value={flag.value} comparator={flag.comparator} unit={flag.unit} limits={limits} />
        )}
        {caption && <p className="mt-0.5 text-xs text-muted tabular">{caption}</p>}
      </div>
      <div className="min-w-0 lg:col-span-2 lg:col-start-2">
        <p className="max-w-[72ch] text-muted">{flag.reason}</p>
        <Source text={flag.source} />
      </div>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 lg:col-start-4 lg:row-span-2 lg:row-start-1 lg:flex-col lg:items-end lg:text-right">
        <div className="text-sm">
          {context === "queue" ? (
            <Link to={`/patients/${flag.patient_id}`} className="font-bold text-methylene-deep underline-offset-2 hover:underline">
              {flag.patient_ref}
            </Link>
          ) : context === "patient" && (
            <Link to={`/reports/${flag.report_id}`} className="font-bold text-methylene-deep underline-offset-2 hover:underline">
              Open report
            </Link>
          )}
          <p className="text-muted tabular">
            <time dateTime={flag.collected_at}>{formatCollected(flag.collected_at)}</time>
          </p>
        </div>
        {flag.status === "open" && (
          // The name starts with the visible word, so voice control finds it (WCAG 2.5.3).
          <button type="button" onClick={onAcknowledge} aria-label={`Acknowledge ${flag.biomarker_name} flag for ${flag.patient_ref}`}
                  className="min-h-10 rounded-control border border-methylene px-3 text-sm font-bold text-methylene-deep hover:bg-methylene-wash">
            Acknowledge
          </button>
        )}
      </div>
      {flag.status !== "open" && (
        <Reviewed by={flag.reviewed_by_name} at={flag.reviewed_at} note={flag.review_note}
                  className="lg:col-span-3 lg:col-start-2" />
      )}
    </li>
  );
}

export function InsightList({ insights, context }: { insights: Insight[]; context: ListContext }) {
  const [acknowledging, setAcknowledging] = useState<Acknowledging | null>(null);
  return (
    <>
      <ul className="overflow-hidden surface">
        {insights.map((insight) => (
          <li key={insight.id} className="grid gap-x-6 gap-y-2 border-b border-rule px-4 py-4 last:border-b-0 hover:bg-mist sm:px-5 lg:grid-cols-[minmax(0,1fr)_auto]">
            <div className="min-w-0">
              <p className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <span className="font-bold">{insight.rule_name}</span>
                <span className="rounded-[4px] border border-edge bg-bench px-1.5 text-xs font-semibold">
                  {insight.disclaimer}
                </span>
                {insight.review_basis === "published_guidance" && (
                  <span className="text-xs text-muted">Checked against published guidance</span>
                )}
              </p>
              <p className="mt-1 max-w-[72ch]">{insight.message}</p>
              <Source text={insight.source} />
            </div>
            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 lg:flex-col lg:items-end lg:text-right">
              <div className="text-sm">
                {context === "queue" ? (
                  <Link to={`/patients/${insight.patient_id}`} className="font-bold text-methylene-deep underline-offset-2 hover:underline">
                    {insight.patient_ref}
                  </Link>
                ) : context === "patient" && (
                  <Link to={`/reports/${insight.report_id}`} className="font-bold text-methylene-deep underline-offset-2 hover:underline">
                    Open report
                  </Link>
                )}
                <p className="text-muted tabular">
                  <time dateTime={insight.collected_at}>{formatCollected(insight.collected_at)}</time>
                </p>
              </div>
              {insight.status === "open" && (
                <button type="button" aria-label={`Acknowledge comment: ${insight.rule_name}`}
                        onClick={() => setAcknowledging({
                          kind: "comment", path: `/insights/${insight.id}/acknowledge`,
                          summary: <><span className="font-semibold text-ink">{insight.rule_name}</span> for {insight.patient_ref}.</>,
                        })}
                        className="min-h-10 rounded-control border border-methylene px-3 text-sm font-bold text-methylene-deep hover:bg-methylene-wash">
                  Acknowledge
                </button>
              )}
            </div>
            {insight.status !== "open" && (
              <Reviewed by={insight.reviewed_by_name} at={insight.reviewed_at} note={insight.review_note}
                        className="lg:col-span-2" />
            )}
          </li>
        ))}
      </ul>
      <AcknowledgeDialog target={acknowledging} onClose={() => setAcknowledging(null)} />
    </>
  );
}

function Source({ text }: { text: string }) {
  return (
    <details className="mt-1 max-w-[72ch] text-sm">
      <summary className={`${SUMMARY} font-semibold text-methylene-deep`}><Chevron />Source</summary>
      <p className="mt-1 text-muted">{text}</p>
    </details>
  );
}

/** Who acknowledged it and when, so every account sees who reviewed it (D-114). A line of its own
 * at the foot of the row, under a hairline, so it reads as the row's outcome (D-116). */
function Reviewed({ by, at, note, className = "" }: { by: string | null; at: string | null; note: string | null; className?: string }) {
  return (
    <p className={`mt-1.5 border-t border-rule pt-2 text-sm text-muted ${className}`}>
      Acknowledged{by && <> by <span className="font-semibold text-ink">{by}</span></>}
      {at && <> on <time dateTime={at}>{formatDateTime(at)}</time></>}
      {note && <span className="block italic">“{note}”</span>}
    </p>
  );
}

function AcknowledgeDialog({ target, onClose }: { target: Acknowledging | null; onClose: () => void }) {
  const titleId = useId();
  const noteId = useId();
  const hintId = useId();
  const queryClient = useQueryClient();
  const announce = useAnnounce();
  // Every screen that lists flags or comments shows the change, wherever it was made.
  const refresh = () => ["flags", "patient", "report"].forEach((key) => queryClient.invalidateQueries({ queryKey: [key] }));
  const acknowledge = useMutation({
    mutationFn: (note: string) => api(target?.path ?? "", { method: "POST", json: { note: note || null } }),
    onSuccess: () => {
      refresh();
      announce(target?.kind === "comment" ? "Comment acknowledged" : "Flag acknowledged");
      onClose();
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === "already_acknowledged") refresh();
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    acknowledge.mutate(String(new FormData(event.currentTarget).get("note") ?? "").trim());
  }

  function close() {
    acknowledge.reset();
    onClose();
  }

  return (
    <Modal open={target !== null} onClose={close} titleId={titleId}>
      {target && (
        <form onSubmit={submit} className="p-6">
          <h2 id={titleId} className="text-lg font-bold">Acknowledge this {target.kind}</h2>
          <p className="mt-2 text-muted">
            {target.summary}{" "}
            {target.kind === "flag" ? "It will leave the open queue, marked as reviewed by you." : "It will be marked as reviewed by you."}
          </p>
          <label htmlFor={noteId} className="mt-5 block font-semibold">Note <span className="font-normal text-muted">(optional)</span></label>
          <p id={hintId} className="text-sm text-muted">For example, who you told and when.</p>
          <textarea id={noteId} name="note" rows={3} maxLength={2000} autoFocus aria-describedby={hintId}
                    className="mt-1.5 w-full rounded-control border border-edge px-3 py-2" />
          {acknowledge.isError && (
            <p role="alert" className="mt-3 rounded-control border-l-4 border-critical bg-critical-wash px-3 py-2 text-sm font-semibold text-critical">
              {acknowledge.error instanceof ApiError ? acknowledge.error.message : `The ${target.kind} could not be acknowledged.`}
            </p>
          )}
          <div className="mt-6 flex flex-wrap justify-end gap-3">
            <button type="button" onClick={close}
                    className="min-h-11 rounded-control border border-edge px-4 font-semibold hover:bg-mist">
              Cancel
            </button>
            <button type="submit" disabled={acknowledge.isPending}
                    className="min-h-11 rounded-control bg-methylene px-4 font-bold text-paper hover:bg-methylene-deep disabled:opacity-70">
              {acknowledge.isPending ? "Acknowledging…" : `Acknowledge ${target.kind}`}
            </button>
          </div>
        </form>
      )}
    </Modal>
  );
}
