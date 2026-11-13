// The audit log (WIREFRAMES §7, FR-ADM-5, FR-SEC-4): who did what and when, newest first,
// filtered by user, action and dates in the lab's time zone. The filters live in the address.

import { type FormEvent } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";

import { api } from "../../api/client";
import type { AuditEntry, Page, UserAdmin } from "../../api/types";
import { SelectField, SubmitButton, TextField } from "../../components/Form";
import { Pager, useOffset } from "../../components/Pager";
import { Empty, ErrorMessage, Loading } from "../../components/States";
import { formatDateTime } from "../../lib/format";

const PAGE_SIZE = 50;

// Every action the API records (backend/app/api), and only those; the log matches an action
// exactly. A backend test keeps this list and the API's in step (D-153).
const ACTIONS = [
  "login", "create_user", "update_user", "add_ranges", "retire_range", "add_thresholds", "add_alias", "seed_reference_data",
  "update_printed_range_check",
  "upload", "view_set_aside", "view_quarantine", "reject_record", "view_flag_queue", "acknowledge_flag", "acknowledge_insight",
  "search_patients", "view_patient_summary", "view_patient_flags", "view_patient_series", "view_patient_reports", "view_report",
  "start_assistant_conversation", "ask_assistant", "view_assistant_conversations",
];
const FILTERS = ["user_id", "action", "from", "to"] as const;

export function AuditPage() {
  const [params, setParams] = useSearchParams();
  const [offset, goTo] = useOffset();
  const users = useQuery({
    queryKey: ["admin", "users", "all"],
    queryFn: ({ signal }) => api<Page<UserAdmin>>("/users?limit=200", { signal }),
  });
  const query = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
  for (const name of FILTERS) if (params.get(name)) query.set(name, params.get(name)!);
  const log = useQuery({
    queryKey: ["admin", "audit", query.toString()],
    queryFn: ({ signal }) => api<Page<AuditEntry>>(`/audit-log?${query}`, { signal }),
    placeholderData: keepPreviousData,
  });

  function filter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const next = new URLSearchParams();
    for (const name of FILTERS) {
      const value = String(data.get(name) ?? "");
      if (value) next.set(name, value);
    }
    setParams(next);
  }

  const total = log.data?.total ?? 0;
  return (
    <>
      <h1 className="text-3xl font-bold tracking-tight">Audit log</h1>
      <p className="mt-1 text-muted" aria-live="polite">{log.data ? `${total} ${total === 1 ? "entry" : "entries"}, newest first` : " "}</p>
      {/* rebuilt once the users arrive, so a user filter from the address shows as chosen */}
      <form onSubmit={filter} key={`${params}-${users.isSuccess}`} aria-label="Filter the audit log"
            className="mt-4 grid gap-4 surface p-4 sm:grid-cols-2 sm:p-5 lg:grid-cols-[1fr_1fr_auto_auto_auto] lg:items-end">
        <SelectField label="User" name="user_id" defaultValue={params.get("user_id") ?? ""}
                     options={[["", "Everyone"], ...(users.data?.items ?? []).map((u): [string, string] => [String(u.id), `${u.full_name} (${u.email})`])]} />
        <SelectField label="Action" name="action" defaultValue={params.get("action") ?? ""}
                     options={[["", "Every action"], ...ACTIONS.map((a): [string, string] => [a, a.replace(/_/g, " ")])]} />
        <TextField label="From" name="from" type="date" defaultValue={params.get("from") ?? ""} />
        <TextField label="To" name="to" type="date" defaultValue={params.get("to") ?? ""} />
        <SubmitButton pending={false}>Filter</SubmitButton>
      </form>
      <div className="mt-6">
        {log.isPending && <Loading label="Loading the audit log" />}
        {log.isError && <ErrorMessage error={log.error} retry={() => log.refetch()} />}
        {log.data && !log.data.items.length && <Empty title="No entries match these filters" />}
        {log.data && log.data.items.length > 0 && (
          <div className="overflow-x-auto surface">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-rule text-muted">
                <tr>
                  <th scope="col" className="px-4 py-2.5 font-semibold sm:px-5">When</th>
                  <th scope="col" className="px-3 py-2.5 font-semibold">Who</th>
                  <th scope="col" className="px-3 py-2.5 font-semibold">Action</th>
                  <th scope="col" className="px-3 py-2.5 font-semibold">Record</th>
                  <th scope="col" className="px-3 py-2.5 font-semibold sm:pr-5">Details</th>
                </tr>
              </thead>
              <tbody>
                {log.data.items.map((e) => (
                  <tr key={e.id} className="border-b border-rule align-top last:border-b-0">
                    <td className="px-4 py-2.5 whitespace-nowrap tabular sm:px-5"><time dateTime={e.at}>{formatDateTime(e.at)}</time></td>
                    <td className="px-3 py-2.5">{e.user_email}</td>
                    <td className="px-3 py-2.5 whitespace-nowrap">{e.action.replace(/_/g, " ")}</td>
                    <td className="px-3 py-2.5 whitespace-nowrap tabular">
                      {/* the patient's reference first, as the patient screens show it; the record id stays for matching */}
                      {e.patient_ref && <span className="block font-semibold">{e.patient_ref}</span>}
                      <span className={e.patient_ref ? "block text-xs text-muted" : undefined}>
                        {e.entity_type.replace(/_/g, " ")}{e.entity_id !== null && ` ${e.entity_id}`}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-xs break-words sm:pr-5">
                      {Object.keys(e.details).length ? <Details details={e.details} /> : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {log.data && <Pager label="Pages of the audit log" offset={offset} total={total} pageSize={PAGE_SIZE} goTo={goTo} />}
      </div>
    </>
  );
}

/** An entry's details as "name: value" pairs rather than raw JSON (D-152). Every value is kept
 *  exactly, since the log is evidence: text as written, an empty text as “”, anything else as JSON. */
function Details({ details }: { details: Record<string, unknown> }) {
  return (
    <dl className="flex flex-wrap gap-x-3 gap-y-0.5">
      {Object.entries(details).map(([name, value]) => (
        <div key={name} className="flex gap-1">
          <dt className="text-muted">{name.replace(/_/g, " ")}:</dt>
          <dd className="font-semibold">{typeof value === "string" ? (value === "" ? "“”" : value) : JSON.stringify(value)}</dd>
        </div>
      ))}
    </dl>
  );
}
