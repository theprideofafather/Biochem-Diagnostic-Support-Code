// Analysis thresholds (WIREFRAMES §7, FR-ADM-2): each test's change (delta) and trend settings.
// Saving new settings retires the active ones, as one change; flags already raised keep pointing at
// the settings they used (D-002, D-056). Both settings need a source.

import { useState, type FormEvent } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "../../api/client";
import type { Page, Threshold } from "../../api/types";
import { useAnnounce } from "../../components/Announcer";
import { AddPanel, Refusal, SelectField, SubmitButton, TextField } from "../../components/Form";
import { Pager, useOffset } from "../../components/Pager";
import { Empty, ErrorMessage, Loading } from "../../components/States";
import { formatDate } from "../../lib/format";
import { BiomarkerFilters, useBiomarkerFilter, useBiomarkers } from "./RangesPage";
import Chevron, { SUMMARY } from "../../components/Chevron";

const PAGE_SIZE = 50;

export function ThresholdsPage() {
  const [biomarker, retired, setBiomarker, setRetired] = useBiomarkerFilter();
  const [offset, goTo] = useOffset();
  const units = Object.fromEntries((useBiomarkers().data ?? []).map((b) => [b.code, b.canonical_unit]));
  const query = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset), include_retired: String(retired) });
  if (biomarker) query.set("biomarker", biomarker);
  const thresholds = useQuery({
    queryKey: ["admin", "thresholds", biomarker, retired, offset],
    queryFn: ({ signal }) => api<Page<Threshold>>(`/analysis-thresholds?${query}`, { signal }),
    placeholderData: keepPreviousData,
  });

  return (
    <>
      <h1 className="text-3xl font-bold tracking-tight">Analysis thresholds</h1>
      <p className="mt-1 max-w-[72ch] text-muted">
        When a change since the last result, or a trend over several, is flagged. New settings for a test replace its
        active ones; flags already raised keep the settings they used.
      </p>
      <AddThreshold />
      <BiomarkerFilters biomarker={biomarker} retired={retired} setBiomarker={setBiomarker} setRetired={setRetired} />
      <div className="mt-4">
        {thresholds.isPending && <Loading label="Loading thresholds" />}
        {thresholds.isError && <ErrorMessage error={thresholds.error} retry={() => thresholds.refetch()} />}
        {thresholds.data && !thresholds.data.items.length && <Empty title="No thresholds match" />}
        {thresholds.data && thresholds.data.items.length > 0 && (
          <ul className="overflow-hidden surface">
            {thresholds.data.items.map((t) => (
              <li key={t.id} className={`grid gap-x-6 gap-y-1 border-b border-rule px-4 py-3 text-sm last:border-b-0 sm:px-5 lg:grid-cols-[6rem_1fr_1fr_auto] ${t.retired_at ? "text-muted" : ""}`}>
                <p className="font-bold">{t.biomarker_code}</p>
                <div>
                  <p><span className="font-semibold">Change: </span>{deltaText(t, units[t.biomarker_code])}</p>
                  <Source text={t.delta_source} />
                </div>
                <div>
                  <p><span className="font-semibold">Trend: </span>{trendText(t, units[t.biomarker_code])}</p>
                  <Source text={t.trend_source} />
                </div>
                <p className="whitespace-nowrap lg:text-right">
                  {t.retired_at ? `Retired ${formatDate(t.retired_at)}` : `Active since ${formatDate(t.valid_from)}`}
                </p>
              </li>
            ))}
          </ul>
        )}
        {thresholds.data && <Pager label="Pages of thresholds" offset={offset} total={thresholds.data.total} pageSize={PAGE_SIZE} goTo={goTo} />}
      </div>
    </>
  );
}

export function deltaText(t: Threshold, unit = ""): string {
  return `at least ${t.delta_abs}${unit && ` ${unit}`} ${t.delta_rule === "both" ? "and" : "or"} ${t.delta_pct}% since a result up to ${t.delta_max_days} days earlier`;
}

export function trendText(t: Threshold, unit = ""): string {
  return `${t.trend_slope_per_30_days}${unit && ` ${unit}`} per 30 days, fitted through the last ${t.trend_window_n} results (at least `
    + `${t.trend_min_points}, over at least ${t.trend_min_span_days} days, none older than ${t.trend_max_age_days} days)`;
}

function Source({ text }: { text: string }) {
  return (
    <details>
      <summary className={`${SUMMARY} font-semibold text-methylene-deep`}><Chevron />Source</summary>
      <p className="mt-1 text-muted">{text}</p>
    </details>
  );
}

function AddThreshold() {
  const biomarkers = useBiomarkers();
  const [code, setCode] = useState("");
  const current = useQuery({
    queryKey: ["admin", "thresholds", code, false, "current"],
    queryFn: ({ signal }) => api<Page<Threshold>>(`/analysis-thresholds?biomarker=${code}&limit=1`, { signal }),
    enabled: code !== "",
  });
  const queryClient = useQueryClient();
  const announce = useAnnounce();
  const add = useMutation({
    mutationFn: (body: unknown) => api<Threshold>("/analysis-thresholds", { method: "POST", json: body }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin", "thresholds"] });
      announce("Thresholds saved");
      setCode("");
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    const whole = (name: string) => Number(data[name]);
    add.mutate({
      biomarker_code: code, delta_rule: data.delta_rule,
      delta_abs: String(data.delta_abs).trim(), delta_pct: String(data.delta_pct).trim(), // exact decimals, as text
      trend_slope_per_30_days: String(data.trend_slope).trim(),
      delta_max_days: whole("delta_max_days"), trend_window_n: whole("trend_window_n"), trend_min_points: whole("trend_min_points"),
      trend_min_span_days: whole("trend_min_span_days"), trend_max_age_days: whole("trend_max_age_days"),
      delta_source: String(data.delta_source).trim(), trend_source: String(data.trend_source).trim(),
    });
  }

  // The test's current settings fill the form, so changing one value is one edit.
  const now = current.data?.items[0];
  const decimal = { inputMode: "decimal" as const, pattern: "[0-9]*[.]?[0-9]+", title: "A number, such as 0.5", required: true, autoComplete: "off" };
  const whole = { type: "number", min: 1, required: true };
  return (
    <AddPanel title="Set a test's thresholds">
      <div className="max-w-md">
        <SelectField label="Test" value={code} onChange={(e) => { add.reset(); setCode(e.target.value); }}
                     options={[["", "Choose a test"], ...(biomarkers.data ?? [])
                       // Random glucose and the coded tests get no delta or trend check, so the API refuses
                       // any settings for them (D-014, R28-03, D-145).
                       .filter((b) => b.code !== "GLU_R" && !b.coded)
                       .map((b): [string, string] => [b.code, `${b.name} (${b.canonical_unit})`])]} />
      </div>
      {code && current.isPending && <Loading label="Loading the current settings" />}
      {/* Without the current settings, an empty form would wrongly say the test has none (R28-03). */}
      {code && current.isError && <ErrorMessage error={current.error} retry={() => current.refetch()} />}
      {code && current.isSuccess && (
        <form key={`${code}-${now?.id ?? "new"}`} onSubmit={submit} className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <fieldset className="grid gap-4 sm:col-span-2 sm:grid-cols-2 lg:col-span-4 lg:grid-cols-4">
            <legend className="mb-1 font-bold">Change since the last result</legend>
            <TextField label="Change of at least" hint="In the test's unit." name="delta_abs" defaultValue={now?.delta_abs} {...decimal} />
            <TextField label="Percentage change of at least" name="delta_pct" defaultValue={now?.delta_pct} {...decimal} />
            <SelectField label="Flag when" name="delta_rule" defaultValue={now?.delta_rule ?? "either"}
                         options={[["either", "either is reached"], ["both", "both are reached"]]} />
            <TextField label="Last result no older than (days)" name="delta_max_days" defaultValue={now?.delta_max_days} {...whole} />
            <div className="sm:col-span-2 lg:col-span-4">
              <TextField label="Source for the change settings" hint="Required." name="delta_source" defaultValue={now?.delta_source} required maxLength={2000} />
            </div>
          </fieldset>
          <fieldset className="grid gap-4 sm:col-span-2 sm:grid-cols-2 lg:col-span-4 lg:grid-cols-4">
            <legend className="mb-1 font-bold">Trend over several results</legend>
            <TextField label="Change per 30 days of at least" name="trend_slope" defaultValue={now?.trend_slope_per_30_days} {...decimal} />
            <TextField label="Fitted through the last (results)" name="trend_window_n" defaultValue={now?.trend_window_n} {...whole} />
            <TextField label="Needing at least (results)" name="trend_min_points" defaultValue={now?.trend_min_points} {...whole} />
            <TextField label="Spread over at least (days)" name="trend_min_span_days" defaultValue={now?.trend_min_span_days} {...whole} />
            <TextField label="Leaving out results older than (days)" name="trend_max_age_days" defaultValue={now?.trend_max_age_days} {...whole} />
            <div className="sm:col-span-2 lg:col-span-3">
              <TextField label="Source for the trend settings" hint="Required." name="trend_source" defaultValue={now?.trend_source} required maxLength={2000} />
            </div>
          </fieldset>
          <div className="sm:col-span-2 lg:col-span-4">
            <p className="mb-2 text-sm text-muted">{now ? "Saving replaces the active settings for this test." : "This test has no active settings yet."}</p>
            <SubmitButton pending={add.isPending}>Save thresholds</SubmitButton>
            <Refusal error={add.error} />
          </div>
        </form>
      )}
    </AddPanel>
  );
}
