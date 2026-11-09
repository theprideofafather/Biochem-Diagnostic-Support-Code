// The flag queue (WIREFRAMES §2, FR-DSH-1, FR-DSH-8): open flags, critical first, newest first,
// grouped under their severity. Each row shows the value against its range, the reason and the
// source, and can be acknowledged with an optional note.

import { useId } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";

import { api } from "../api/client";
import type { Flag, FlagType, Page, Severity } from "../api/types";
import { Pager, useOffset } from "../components/Pager";
import { FlagList } from "../components/Review";
import { Empty, ErrorMessage, Loading } from "../components/States";
import { SEVERITY_HEADING } from "../lib/format";

const PAGE_SIZE = 50;
const SEVERITIES: Severity[] = ["critical", "abnormal", "info"];
const TYPE_NAME: Record<FlagType, string> = { range: "Out of range", delta: "Change since last result", trend: "Trend" };

export function FlagQueuePage() {
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "open";
  const severity = params.get("severity") ?? "";
  const type = params.get("type") ?? "";
  const [offset, goTo] = useOffset();

  const query = new URLSearchParams({ status, limit: String(PAGE_SIZE), offset: String(offset) });
  if (severity) query.set("severity", severity);
  if (type) query.set("type", type);
  const flags = useQuery({
    queryKey: ["flags", status, severity, type, offset],
    queryFn: ({ signal }) => api<Page<Flag>>(`/flags?${query}`, { signal }),
    placeholderData: keepPreviousData,
  });

  function setFilter(name: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    next.delete("offset");
    setParams(next, { replace: true });
  }

  const total = flags.data?.total ?? 0;
  const groups = SEVERITIES.map((s) => ({ severity: s, items: flags.data?.items.filter((f) => f.severity === s) ?? [] }))
    .filter((g) => g.items.length);

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Flag queue</h1>
          <p className="mt-1 text-muted" aria-live="polite">
            {flags.data ? describeCount(total, status) : " "}
          </p>
        </div>
        <form className="flex flex-wrap gap-3" onSubmit={(e) => e.preventDefault()} aria-label="Filter flags">
          <Filter label="Status" value={status} onChange={(v) => setFilter("status", v === "open" ? "" : v)}
                  options={[["open", "Open"], ["acknowledged", "Acknowledged"], ["all", "All"]]} />
          <Filter label="Severity" value={severity} onChange={(v) => setFilter("severity", v)}
                  options={[["", "All severities"], ...SEVERITIES.map((s) => [s, SEVERITY_HEADING[s]] as [string, string])]} />
          <Filter label="Type" value={type} onChange={(v) => setFilter("type", v)}
                  options={[["", "All types"], ...(Object.entries(TYPE_NAME) as [string, string][])]} />
        </form>
      </div>

      <div className="mt-6">
        {flags.isPending && <Loading label="Loading flags" />}
        {flags.isError && <ErrorMessage error={flags.error} retry={() => flags.refetch()} />}
        {flags.data && !flags.data.items.length && (
          severity || type || status !== "open" ? (
            <Empty title="No flags match these filters">Try another status, severity or type.</Empty>
          ) : (
            <Empty title="No open flags">Every flag has been acknowledged.</Empty>
          )
        )}
        {groups.map((group) => (
          <section key={group.severity} aria-labelledby={`group-${group.severity}`} className="mb-8">
            <h2 id={`group-${group.severity}`} className="mb-2 flex items-baseline gap-2 text-lg font-bold">
              {SEVERITY_HEADING[group.severity]}
              {group.severity === "critical" ? (
                // The one thing on the page that moves on its own: a ring spreads from the count of
                // critical flags three times as the queue opens, then rests (D-096).
                <span className="inline-grid min-w-7 animate-beacon place-items-center rounded-full bg-critical px-2 text-sm font-bold text-paper tabular">
                  {group.items.length}
                </span>
              ) : (
                <span className="text-base font-normal text-muted">{group.items.length}</span>
              )}
            </h2>
            <FlagList flags={group.items} context="queue" />
          </section>
        ))}
        {flags.data && <Pager label="Pages of flags" offset={offset} total={total} pageSize={PAGE_SIZE} goTo={goTo} />}
      </div>
    </>
  );
}

function describeCount(total: number, status: string): string {
  const noun = total === 1 ? "flag" : "flags";
  if (status === "open") return `${total} open ${noun}, critical first`;
  if (status === "acknowledged") return `${total} acknowledged ${noun}`;
  return `${total} ${noun}`;
}

function Filter({ label, value, onChange, options }: {
  label: string; value: string; onChange: (value: string) => void; options: [string, string][];
}) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-semibold">{label}</label>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)}
              className="mt-1 min-h-10 rounded-control border border-edge bg-paper px-2.5">
        {options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
      </select>
    </div>
  );
}
