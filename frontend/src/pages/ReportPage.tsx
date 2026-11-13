// One report (WIREFRAMES §4, FR-DSH-5): every result with its status and the range it was compared
// with, beside the range the lab printed (for comparison only, Q8); how a converted value was
// converted (D-011); and the report's flags and comments.

import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";

import { api } from "../api/client";
import type { ReportDetail, Result } from "../api/types";
import { FlagList, InsightList } from "../components/Review";
import { Empty, ErrorMessage, Loading } from "../components/States";
import { StatusTag } from "../components/StatusTag";
import { describePatient, formatCollected, PANELS, resultLook, shownValue, usedRangeText } from "../lib/format";

export function ReportPage() {
  const reportId = Number(useParams().reportId);
  const valid = Number.isInteger(reportId) && reportId > 0;
  const report = useQuery({
    queryKey: ["report", reportId],
    queryFn: ({ signal }) => api<ReportDetail>(`/reports/${reportId}`, { signal }),
    enabled: valid,
  });

  if (!valid) return <Empty title="There is no report at this address." />;
  if (report.isPending) return <Loading label="Loading report" />;
  if (report.isError) return <ErrorMessage error={report.error} retry={() => report.refetch()} />;
  const r = report.data;
  const results = [...r.results].sort((a, b) => PANELS.indexOf(a.biomarker.panel) - PANELS.indexOf(b.biomarker.panel)
    || a.biomarker.display_order - b.biomarker.display_order);

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">
            Report for {r.patient.anon_ref}
            <span className="font-normal text-muted">, collected <time dateTime={r.collected_at}>{formatCollected(r.collected_at)}</time></span>
          </h1>
          <p className="mt-1 text-muted">
            {describePatient({ ...r.patient, age_at_last_report: r.age_at_collection_years })} at collection
            {" · "}from {r.filename}{r.layout && ` (layout ${r.layout.toUpperCase()})`}
            {r.source_report_ref && <> · lab reference {r.source_report_ref}</>}
          </p>
        </div>
        <Link to={`/patients/${r.patient.id}`} className="font-semibold text-methylene-deep underline underline-offset-2">
          Patient overview
        </Link>
      </div>

      <section aria-labelledby="results" className="mt-6">
        <h2 id="results" className="mb-2 text-lg font-bold">Results</h2>
        {results.length ? (
          <div className="overflow-x-auto surface">
            <table className="w-full text-left">
              <thead className="border-b border-rule text-sm text-muted">
                <tr>
                  <th scope="col" className="px-4 py-2.5 font-semibold sm:px-5">Test</th>
                  <th scope="col" className="px-4 py-2.5 font-semibold">Result</th>
                  <th scope="col" className="px-4 py-2.5 font-semibold">Status</th>
                  <th scope="col" className="px-4 py-2.5 font-semibold">Range used</th>
                  <th scope="col" className="px-4 py-2.5 font-semibold sm:pr-5">Lab printed</th>
                </tr>
              </thead>
              <tbody>
                {results.map((result) => <ResultRow key={result.id} result={result} />)}
              </tbody>
            </table>
          </div>
        ) : <Empty title="This report has no results in scope." />}
      </section>

      <section aria-labelledby="report-flags" className="mt-10">
        <h2 id="report-flags" className="mb-2 flex items-baseline gap-2 text-lg font-bold">
          Flags <span className="text-base font-normal text-muted">{r.flags.length}</span>
        </h2>
        {r.flags.length ? <FlagList flags={r.flags} context="report" /> : <Empty title="No flags on this report" />}
      </section>

      <section aria-labelledby="report-comments" className="mt-10">
        <h2 id="report-comments" className="mb-2 flex items-baseline gap-2 text-lg font-bold">
          Comments <span className="text-base font-normal text-muted">{r.insights.length}</span>
        </h2>
        {r.insights.length ? <InsightList insights={r.insights} context="report" /> : <Empty title="No comments on this report" />}
      </section>
    </>
  );
}

function ResultRow({ result }: { result: Result }) {
  const { conversion } = result;
  const converted = Number(conversion.multiplier) !== 1 || Number(conversion.offset) !== 0;
  return (
    <tr className="border-b border-rule align-top last:border-b-0">
      <th scope="row" className="px-4 py-3 font-semibold sm:px-5">
        {result.biomarker.name}
        {converted && (
          <span className="mt-0.5 block max-w-[48ch] text-sm font-normal text-muted">
            <span aria-hidden="true">↳ </span>Reported as “{result.raw_name} {result.raw_value} {result.raw_unit}”,
            converted × {conversion.multiplier}{Number(conversion.offset) !== 0 && ` + ${conversion.offset}`}.{" "}
            Source: {conversion.source}
          </span>
        )}
      </th>
      <td className="px-4 py-3 whitespace-nowrap tabular">
        <span className="font-bold">{shownValue(result).text}</span>{" "}
        <span className="text-sm text-muted">{shownValue(result).unit}</span>
      </td>
      <td className="px-4 py-3"><StatusTag look={resultLook(result)} /></td>
      <td className="px-4 py-3 tabular">
        <span className="whitespace-nowrap">{result.answer != null ? "A finding, not a number" : usedRangeText(result.range_used)}</span>
        {result.range_used && (
          <span className="block text-sm text-muted">
            {result.range_used.band}{result.range_used.as_printed && ", compared as printed"}
          </span>
        )}
      </td>
      <td className="px-4 py-3 text-muted tabular sm:pr-5">{result.printed_range_text ?? "—"}</td>
    </tr>
  );
}
