// Comment rules (WIREFRAMES §7, FR-ADM-4): read only. The rules come from a seed file the expert
// reviewed (Q12, D-047), so a change goes through review and the seed file, never a form here.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api } from "../../api/client";
import type { InsightRule } from "../../api/types";
import { Empty, ErrorMessage, Loading } from "../../components/States";
import { formatDate } from "../../lib/format";
import Chevron, { SUMMARY } from "../../components/Chevron";

export function RulesPage() {
  // A replaced version is kept (D-111); it is shown only when asked for, as on Ranges and Thresholds.
  const [retired, setRetired] = useState(false);
  const rules = useQuery({
    queryKey: ["admin", "rules", retired],
    queryFn: ({ signal }) => api<InsightRule[]>(`/insight-rules?include_retired=${retired}`, { signal }),
  });
  return (
    <>
      <h1 className="text-3xl font-bold tracking-tight">Comment rules</h1>
      <p className="mt-1 max-w-[72ch] text-muted">
        The interpretive comments the system may add, each reviewed by the consulting scientist. They are read only
        here: a change is reviewed first, then made in the seed file and loaded as the rule's next version.
      </p>
      <form className="mt-4" onSubmit={(e) => e.preventDefault()} aria-label="Filter">
        <label className="flex min-h-10 items-center gap-2 font-semibold">
          <input type="checkbox" checked={retired} onChange={(e) => setRetired(e.target.checked)} className="size-5 accent-methylene" />
          Show replaced versions too
        </label>
      </form>
      <div className="mt-6">
        {rules.isPending && <Loading label="Loading rules" />}
        {rules.isError && <ErrorMessage error={rules.error} retry={() => rules.refetch()} />}
        {rules.data && !rules.data.length && <Empty title="No rules loaded" />}
        {rules.data && rules.data.length > 0 && (
          <ul className="overflow-hidden surface">
            {rules.data.map((rule) => (
              <li key={`${rule.code}-${rule.version}`} className={`border-b border-rule px-4 py-4 last:border-b-0 sm:px-5 ${rule.is_active ? "" : "text-muted"}`}>
                <p className="flex flex-wrap items-baseline gap-x-3">
                  <span className="font-mono text-sm font-semibold">{rule.code}</span>
                  <span className="font-bold">{rule.name}</span>
                  <span className="text-sm text-muted">
                    version {rule.version} · {rule.retired_at ? `replaced ${formatDate(rule.retired_at)}` : rule.is_active ? "active" : "inactive"}
                    {rule.expert_reviewed_at && <> · reviewed {formatDate(rule.expert_reviewed_at)}{rule.expert_reviewed_by && ` by ${rule.expert_reviewed_by}`}</>}
                    {rule.guidance_checked_at && <> · checked against published guidance {formatDate(rule.guidance_checked_at)}</>}
                  </span>
                </p>
                <p className="mt-1 max-w-[80ch]">{rule.message}</p>
                <details className="mt-1 text-sm">
                  <summary className={`${SUMMARY} font-semibold text-methylene-deep`}><Chevron />Condition and source</summary>
                  <pre className="mt-1 overflow-x-auto rounded-control bg-bench p-2 text-xs">{JSON.stringify(rule.condition, null, 2)}</pre>
                  <p className="mt-1 text-muted">{rule.source_reference}</p>
                </details>
              </li>
            ))}
          </ul>
        )}
      </div>
    </>
  );
}
