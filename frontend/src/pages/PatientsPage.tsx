// Patients search (WIREFRAMES §3, FR-DSH-2): find a patient by anonymised reference. A search runs
// when the user asks for it, not on every key: each one is written to the audit log (FR-SEC-4).

import { useId, type FormEvent } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";

import { api } from "../api/client";
import type { Page, Patient } from "../api/types";
import { Pager, useOffset } from "../components/Pager";
import { Empty, ErrorMessage, Loading } from "../components/States";
import { formatDate } from "../lib/format";

const PAGE_SIZE = 50;

export function PatientsPage() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const [offset, goTo] = useOffset();
  const searchId = useId();

  const query = new URLSearchParams({ q, limit: String(PAGE_SIZE), offset: String(offset) });
  const patients = useQuery({
    queryKey: ["patients", q, offset],
    queryFn: ({ signal }) => api<Page<Patient>>(`/patients?${query}`, { signal }),
    placeholderData: keepPreviousData,
  });

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = String(new FormData(event.currentTarget).get("q") ?? "").trim();
    setParams(text ? { q: text } : {});
  }

  const total = patients.data?.total ?? 0;
  return (
    <>
      <h1 className="text-3xl font-bold tracking-tight">Patients</h1>
      <form role="search" onSubmit={search} className="mt-4 flex flex-wrap items-end gap-3">
        <div>
          <label htmlFor={searchId} className="block text-sm font-semibold">Patient reference</label>
          <input id={searchId} name="q" type="search" defaultValue={q} key={q} maxLength={100}
                 placeholder="For example, PT-0042" autoComplete="off"
                 className="mt-1 min-h-10 w-72 max-w-full rounded-control border border-edge bg-paper px-3" />
        </div>
        <button type="submit" className="min-h-10 rounded-control bg-methylene px-4 font-bold text-paper hover:bg-methylene-deep">
          Search
        </button>
      </form>
      <p className="mt-3 text-muted" aria-live="polite">
        {patients.data ? `${total} ${total === 1 ? "patient" : "patients"}${q ? ` matching “${q}”` : ""}` : " "}
      </p>

      <div className="mt-3">
        {patients.isPending && <Loading label="Loading patients" />}
        {patients.isError && <ErrorMessage error={patients.error} retry={() => patients.refetch()} />}
        {patients.data && !patients.data.items.length && (
          q ? <Empty title={`No patient reference matches “${q}”`}>Check the reference and search again.</Empty>
            : <Empty title="No patients yet">Patients appear here once a lab file has been uploaded.</Empty>
        )}
        {patients.data && patients.data.items.length > 0 && (
          <div className="overflow-x-auto surface">
            <table className="w-full text-left">
              <caption className="sr-only">Patients, most recent report first</caption>
              <thead className="border-b border-rule text-sm text-muted">
                <tr>
                  <th scope="col" className="px-4 py-2.5 font-semibold sm:px-5">Reference</th>
                  <th scope="col" className="px-4 py-2.5 font-semibold">Sex</th>
                  <th scope="col" className="px-4 py-2.5 font-semibold">Age</th>
                  <th scope="col" className="px-4 py-2.5 font-semibold">Last report</th>
                  <th scope="col" className="px-4 py-2.5 text-right font-semibold">Reports</th>
                  <th scope="col" className="px-4 py-2.5 text-right font-semibold sm:pr-5">Open flags</th>
                </tr>
              </thead>
              <tbody className="tabular">
                {patients.data.items.map((patient) => (
                  <tr key={patient.id} className="border-b border-rule last:border-b-0 hover:bg-mist/60">
                    <th scope="row" className="px-4 py-3 sm:px-5">
                      <Link to={`/patients/${patient.id}`} className="font-bold text-methylene-deep underline-offset-2 hover:underline">
                        {patient.anon_ref}
                      </Link>
                    </th>
                    <td className="px-4 py-3">{patient.sex === "M" ? "Male" : "Female"}</td>
                    <td className="px-4 py-3">{patient.age_at_last_report ?? "Adult"}</td>
                    <td className="px-4 py-3">
                      {patient.last_collected_at
                        ? <time dateTime={patient.last_collected_at}>{formatDate(patient.last_collected_at)}</time>
                        : "—"}
                    </td>
                    <td className="px-4 py-3 text-right">{patient.report_count}</td>
                    <td className={`px-4 py-3 text-right sm:pr-5 ${patient.open_flag_count ? "font-bold" : "text-muted"}`}>
                      {patient.open_flag_count}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {patients.data && <Pager label="Pages of patients" offset={offset} total={total} pageSize={PAGE_SIZE} goTo={goTo} />}
      </div>
    </>
  );
}
