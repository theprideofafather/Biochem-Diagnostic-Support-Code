// The patient overview (WIREFRAMES §3, FR-DSH-3 to FR-DSH-5): the latest result of each test, a
// chart of the chosen test over time, what is still open, and the report history. The chosen test
// and period live in the address, so a shared link or the back button shows the same view.

import { useId, useState } from "react";
import { keepPreviousData, queryOptions, useQuery, type UseQueryResult } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router";

import { api, ApiError } from "../api/client";
import type { Flag, Page, PatientSummary, ReportListItem, Result, Series } from "../api/types";
import AiMark from "../components/AiMark";
import { FlagList, InsightList } from "../components/Review";
import { Empty, ErrorMessage, Loading } from "../components/States";
import { StatusTag } from "../components/StatusTag";
import { describePatient, formatDate, formatCollected, labDateMonthsAgo, PANEL_NAME, PANELS, resultLook, shownValue } from "../lib/format";

// The chart's code, Recharts and all, is a 366 KB file of its own in the build (Recharts alone is
// about 330 KB; D-090, D-128). It is fetched and started
// on its own, at the same time as the patient's data, instead of before the data is even asked for
// (D-090). The page asks for it as it opens, not when the chart is first drawn. It is loaded like
// the data, through a query, so a failed download (a dropped connection, or a tab left open across
// a new release) shows an error with "Try again" in the chart's place instead of breaking the page
// (R38-02).
const chartCodeQuery = queryOptions({
  queryKey: ["chart-code"],
  queryFn: () => import("../components/TrendChart"),
  staleTime: Infinity,
  structuralSharing: false,
});

// The AI assistant's code, with its Markdown reader, is fetched only when the assistant is opened
// (D-144), the same way as the chart's.
const assistantCodeQuery = queryOptions({
  queryKey: ["assistant-code"],
  queryFn: () => import("../components/Assistant"),
  staleTime: Infinity,
  structuralSharing: false,
});

const PERIODS: [string, string][] = [["", "All results"], ["6", "Last 6 months"], ["12", "Last year"], ["24", "Last 2 years"]];

/** A period from the address, or all results for anything else: an edited address can't break the chart. */
const knownPeriod = (value: string | null) => (PERIODS.some(([v]) => v === value) ? value! : "");

const reportsQuery = (patientId: number) => queryOptions({
  queryKey: ["patient", patientId, "reports"],
  queryFn: ({ signal }) => api<ReportListItem[]>(`/patients/${patientId}/reports`, { signal }),
});

/** The chart: the chosen test over the period. With no test chosen, the server picks the one the
 * chart opens on, the patient's most serious latest result, so a critical value is in the chart
 * from the start and the page need not wait for the summary to ask for it (D-088). */
function seriesQuery(patientId: number, test: string | null, period: string) {
  const query = new URLSearchParams(test ? { biomarker: test } : {});
  if (period) query.set("from", labDateMonthsAgo(Number(period)));
  return queryOptions({
    queryKey: ["patient", patientId, "series", test, period],
    queryFn: ({ signal }) => api<Series>(`/patients/${patientId}/series${query.size ? `?${query}` : ""}`, { signal }),
    placeholderData: keepPreviousData,
  });
}

export function PatientOverviewPage() {
  const patientId = Number(useParams().patientId);
  const [params] = useSearchParams();
  const known = Number.isInteger(patientId) && patientId > 0;
  const summary = useQuery({
    queryKey: ["patient", patientId, "summary"],
    queryFn: ({ signal }) => api<PatientSummary>(`/patients/${patientId}/summary`, { signal }),
    enabled: known,
  });
  // The report history and the chart need nothing from the summary, so they are asked for at the
  // same time rather than after the summary has arrived and been drawn (D-084, D-088). The parts of
  // the page that show them read the same queries.
  useQuery({ ...reportsQuery(patientId), enabled: known });
  useQuery({ ...seriesQuery(patientId, params.get("test"), knownPeriod(params.get("period"))), enabled: known });
  useQuery(chartCodeQuery);

  if (!known) return <Empty title="There is no patient at this address." />;
  if (summary.isPending) return <Loading label="Loading patient" />;
  if (summary.isError) return <ErrorMessage error={summary.error} retry={() => summary.refetch()} />;
  const { patient, latest_results, open_flags, open_insights } = summary.data;

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">{patient.anon_ref}</h1>
          <p className="mt-1 text-muted">
            {describePatient(patient)}
            {patient.last_collected_at && <> · last report <time dateTime={patient.last_collected_at}>{formatDate(patient.last_collected_at)}</time></>}
          </p>
        </div>
        <Link to="/patients" className="font-semibold text-methylene-deep underline underline-offset-2">All patients</Link>
      </div>

      <LatestAndTrend patientId={patientId} results={latest_results} />

      <OpenFlags patientId={patientId} first={open_flags} total={patient.open_flag_count} />

      <section aria-labelledby="open-comments" className="mt-10">
        <h2 id="open-comments" className="mb-2 flex items-baseline gap-2 text-lg font-bold">
          Open comments <span className="text-base font-normal text-muted">{open_insights.length}</span>
        </h2>
        {open_insights.length ? <InsightList insights={open_insights} context="patient" />
          : <Empty title="No open comments" />}
      </section>

      <AssistantSection patientId={patientId} />

      <ReportHistory patientId={patientId} />
    </>
  );
}

/** The AI assistant (D-144), closed until asked for: it is only ever on a patient's record. Its
 *  panel opens on a band of the stain blue that frames the app, so the AI's part of the record is
 *  never mistaken for the white panels of the rule-based flags and comments (D-151). */
function AssistantSection({ patientId }: { patientId: number }) {
  const [open, setOpen] = useState(false);
  const code = useQuery({ ...assistantCodeQuery, enabled: open });
  return (
    <section aria-labelledby="ai-assistant" className="mt-10">
      <h2 id="ai-assistant" className="mb-2 text-lg font-bold">AI assistant</h2>
      <div className="surface overflow-hidden">
        {/* Icon, text and button share one grid: on a phone the button sits under the text, lined up with
            it rather than with the icon; from tablet width it moves to the right of the text. */}
        <div data-on-stain
             className="grid grid-cols-[auto_minmax(0,1fr)] items-start gap-x-4 gap-y-4 bg-stain bg-[radial-gradient(ellipse_at_100%_0%,rgb(52_70_168/0.55),transparent_60%)] px-5 py-5 text-paper sm:grid-cols-[auto_minmax(0,1fr)_auto] sm:px-6">
          <AiMark className="size-11 bg-paper/10 ring-1 ring-paper/25" />
          <div className="min-w-0">
            <p className="text-lg font-bold leading-snug">Ask about this patient's results</p>
            <p className="mt-1 max-w-[66ch] text-sm leading-relaxed text-stain-soft">
              It suggests conditions the results are consistent with and answers follow-up questions.
              Its answers are AI suggestions, not a diagnosis, and it never suggests treatment.
            </p>
          </div>
          {!open && (
            <button type="button" onClick={() => setOpen(true)}
                    className="col-start-2 min-h-11 justify-self-start rounded-control bg-paper px-5 font-bold text-stain hover:bg-methylene-wash sm:col-start-3 sm:ml-2 sm:self-center">
              Ask the AI assistant
            </button>
          )}
        </div>
        {open && (
          <div className="px-5 py-5 sm:px-6">
            {code.isPending ? <Loading label="Loading the AI assistant" />
              : code.isError ? <ErrorMessage error={code.error} retry={() => code.refetch()} />
              : <code.data.default patientId={patientId} />}
          </div>
        )}
      </div>
    </section>
  );
}

const FLAG_PAGE = 200;

/** Every open flag of the patient, a page at a time, in the summary's order. A flag acknowledged or
 *  raised while the pages are read moves the rest along by one, so a flag could be skipped or come
 *  twice. Then the count changes, or an id repeats, and the list is read again from the start
 *  (R37-01). If it keeps changing, the reader is asked to try again rather than shown a list that
 *  may be missing a flag. */
async function allOpenFlags(patientId: number, signal: AbortSignal): Promise<Flag[]> {
  for (let attempt = 0; attempt < 3; attempt++) {
    const flags = new Map<number, Flag>();
    let total: number | undefined;
    let moved = false;
    for (let offset = 0; !moved && offset < (total ?? 1); offset += FLAG_PAGE) {
      const page = await api<Page<Flag>>(`/patients/${patientId}/flags?limit=${FLAG_PAGE}&offset=${offset}`, { signal });
      moved = (total !== undefined && page.total !== total) || page.items.some((f) => flags.has(f.id));
      total = page.total;
      for (const f of page.items) flags.set(f.id, f);
    }
    if (!moved && flags.size === total) return [...flags.values()];
  }
  // An ApiError, so the message is shown (R38-01); a conflict, so the query isn't retried on its own.
  throw new ApiError(409, "flags_changed", "The open flags kept changing while they were read. Try again.");
}

/** The most serious open flags, as the summary sends them, and the rest when asked for (D-084).
 *  A patient never reviewed can have hundreds; drawing them all made the page slow to open. */
function OpenFlags({ patientId, first, total }: { patientId: number; first: Flag[]; total: number }) {
  const [showAll, setShowAll] = useState(false);
  const all = useQuery({
    queryKey: ["patient", patientId, "open-flags"],
    queryFn: ({ signal }) => allOpenFlags(patientId, signal),
    enabled: showAll,
  });
  const flags = showAll && all.data ? all.data : first;
  const count = showAll && all.data ? all.data.length : total;
  return (
    <section aria-labelledby="open-flags" className="mt-10">
      <h2 id="open-flags" className="mb-2 flex items-baseline gap-2 text-lg font-bold">
        Open flags <span className="text-base font-normal text-muted">{count}</span>
      </h2>
      {flags.length ? <FlagList flags={flags} context="patient" />
        : <Empty title="No open flags">Every flag for this patient has been acknowledged.</Empty>}
      {showAll && all.isPending && <Loading label="Loading every open flag" />}
      {showAll && all.isError && <ErrorMessage error={all.error} retry={() => all.refetch()} />}
      {!showAll && total > first.length && (
        <div className="mt-3">
          <p className="text-sm text-muted">Showing the {first.length} most serious, newest first.</p>
          <button type="button" onClick={() => setShowAll(true)}
                  className="mt-2 min-h-11 rounded-control border border-edge bg-paper px-4 font-semibold hover:bg-mist">
            Show all {total} open flags
          </button>
        </div>
      )}
    </section>
  );
}

/** The latest results beside the chart; choosing a result's test shows it in the chart. */
function LatestAndTrend({ patientId, results }: { patientId: number; results: Result[] }) {
  const [params, setParams] = useSearchParams();
  const panel = params.get("panel") ?? "";
  const sorted = [...results].sort((a, b) => PANELS.indexOf(a.biomarker.panel) - PANELS.indexOf(b.biomarker.panel)
    || a.biomarker.display_order - b.biomarker.display_order);
  const chosen = params.get("test");
  const period = knownPeriod(params.get("period"));
  const chart = useQuery(seriesQuery(patientId, chosen, period));
  const test = chosen ?? chart.data?.biomarker.code ?? ""; // the server's choice until one is made
  const shown = sorted.filter((r) => !panel || r.biomarker.panel === panel);
  const panelId = useId();

  function set(name: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    setParams(next, { replace: true });
  }

  if (!results.length) {
    return <div className="mt-6"><Empty title="No results yet">This patient's reports have no results in scope.</Empty></div>;
  }

  return (
    <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(20rem,26rem)_minmax(0,1fr)]">
      <section aria-labelledby="latest" className="surface p-4 sm:p-5">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h2 id="latest" className="text-lg font-bold">Latest results</h2>
          <div>
            <label htmlFor={panelId} className="block text-sm font-semibold">Panel</label>
            <select id={panelId} value={panel} onChange={(e) => set("panel", e.target.value)}
                    className="mt-1 min-h-10 rounded-control border border-edge bg-paper px-2.5">
              <option value="">All panels</option>
              {PANELS.map((p) => <option key={p} value={p}>{PANEL_NAME[p]}</option>)}
            </select>
          </div>
        </div>
        <p className="mt-1 text-sm text-muted">Choose a test to see it over time.</p>
        {PANELS.filter((p) => shown.some((r) => r.biomarker.panel === p)).map((p) => (
          <div key={p} className="mt-4">
            <h3 className="px-2 text-sm font-bold text-muted">{PANEL_NAME[p]}</h3>
            <ul className="mt-1">
              {shown.filter((r) => r.biomarker.panel === p).map((result) => (
                <li key={result.id}>
                  <button type="button" aria-pressed={result.biomarker.code === test}
                          onClick={() => {
                            set("test", result.biomarker.code);
                            // on a tablet the chart sits below this list; bring it into view (on a wide screen it already is)
                            document.getElementById("trend")?.closest("section")?.scrollIntoView?.({ block: "nearest" });
                          }}
                          className="grid min-h-11 w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 rounded-control px-2 py-1.5 text-left hover:bg-mist aria-pressed:bg-methylene-wash aria-pressed:shadow-[inset_3px_0_0_var(--color-methylene)] forced-colors:aria-pressed:outline-2">
                    <span className="min-w-0">
                      <span className="block font-semibold leading-snug">{result.biomarker.name}</span>
                      <span className="tabular">
                        <span className="font-bold">{shownValue(result).text}</span>{" "}
                        <span className="text-sm text-muted">{shownValue(result).unit}</span>
                      </span>
                    </span>
                    <StatusTag look={resultLook(result)} />
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ))}
        {!shown.length && <p className="mt-4 text-muted">No results in this panel.</p>}
      </section>

      <Trend series={chart} period={period} knownName={results.find((r) => r.biomarker.code === chosen)?.biomarker.name}
             setPeriod={(value) => set("period", value)} />
    </div>
  );
}

function Trend({ series, period, knownName, setPeriod }: {
  series: UseQueryResult<Series>; period: string; knownName?: string; setPeriod: (value: string) => void;
}) {
  const periodId = useId();
  const chartCode = useQuery(chartCodeQuery);
  const Chart = chartCode.data?.TrendChart;
  const name = series.data?.biomarker.name ?? knownName; // the name, not the code, while it loads
  const loading = <Loading label={`Loading ${name ?? "the chart"}`} />;
  return (
    <section aria-labelledby="trend" className="min-w-0 self-start surface p-4 sm:p-5 lg:sticky lg:top-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 id="trend" className="text-lg font-bold">
          {name ? `${name} over time` : "Over time"}{series.data?.biomarker.canonical_unit && <span className="font-normal text-muted"> ({series.data.biomarker.canonical_unit})</span>}
        </h2>
        <div>
          <label htmlFor={periodId} className="block text-sm font-semibold">Period</label>
          <select id={periodId} value={period} onChange={(e) => setPeriod(e.target.value)}
                  className="mt-1 min-h-10 rounded-control border border-edge bg-paper px-2.5">
            {PERIODS.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
          </select>
        </div>
      </div>
      <div className="mt-4">
        {series.isPending && loading}
        {series.isError && <ErrorMessage error={series.error} retry={() => series.refetch()} />}
        {series.data && (!series.data.points.length
          ? <Empty title={`No ${name} results in this period`}>Choose a longer period.</Empty>
          : Chart ? <Chart series={series.data} />
          : chartCode.isError ? <ErrorMessage error={chartCode.error} retry={() => chartCode.refetch()} />
          : loading)}
      </div>
    </section>
  );
}

function ReportHistory({ patientId }: { patientId: number }) {
  const reports = useQuery(reportsQuery(patientId));
  return (
    <section aria-labelledby="history" className="mt-10">
      <h2 id="history" className="mb-2 text-lg font-bold">Report history</h2>
      {reports.isPending && <Loading label="Loading reports" />}
      {reports.isError && <ErrorMessage error={reports.error} retry={() => reports.refetch()} />}
      {reports.data && !reports.data.length && <Empty title="No reports" />}
      {reports.data && reports.data.length > 0 && (
        <ul className="overflow-hidden surface">
          {reports.data.map((report) => (
            <li key={report.id} className="flex flex-wrap items-center gap-x-6 gap-y-1 border-b border-rule px-4 py-3 last:border-b-0 sm:px-5">
              <Link to={`/reports/${report.id}`} className="font-bold text-methylene-deep underline-offset-2 hover:underline tabular">
                <time dateTime={report.collected_at}>{formatCollected(report.collected_at)}</time>
              </Link>
              <span className="min-w-0 truncate text-muted">{report.filename}</span>
              <span className="ml-auto text-sm tabular">
                {report.result_count} {report.result_count === 1 ? "result" : "results"} ·{" "}
                <span className={report.open_flag_count ? "font-bold" : "text-muted"}>
                  {report.open_flag_count} open of {report.flag_count} {report.flag_count === 1 ? "flag" : "flags"}
                </span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
