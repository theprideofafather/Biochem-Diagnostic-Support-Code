// Reference ranges (WIREFRAMES §7, FR-ADM-2). No edit in place: a change adds the new range and
// retires the one it replaces, as one change, so stored results and flags keep the range they used
// (D-002). The API refuses a change that leaves ranges overlapping or an adult without a range
// (D-056), and says why; the form shows its words. Every range needs a source. A range may also
// hold its limits in a conventional unit, as the guideline writes them (D-075).

import { useRef, useState, type FormEvent } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router";

import { api } from "../../api/client";
import type { Biomarker, Page, RangeAdmin } from "../../api/types";
import { useAnnounce } from "../../components/Announcer";
import { AddPanel, optional, Refusal, SelectField, SubmitButton, TextField } from "../../components/Form";
import { Pager, useOffset } from "../../components/Pager";
import { Empty, ErrorMessage, Loading } from "../../components/States";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { ageBandText, criticalText, formatDate, rangeText } from "../../lib/format";
import Chevron, { SUMMARY } from "../../components/Chevron";

const PAGE_SIZE = 50;
const SEX: [string, string][] = [["any", "Any"], ["M", "Male"], ["F", "Female"]];
const sexName = (sex: string) => SEX.find(([s]) => s === sex)?.[1] ?? sex;

export function useBiomarkers() {
  return useQuery({
    queryKey: ["biomarkers"],
    queryFn: ({ signal }) => api<Biomarker[]>("/biomarkers", { signal }),
    staleTime: Infinity, // a fixed list of 19 (D-007)
  });
}

/** The biomarker filter in the address, shared by the ranges and thresholds screens. */
export function useBiomarkerFilter(): [string, boolean, (code: string) => void, (on: boolean) => void] {
  const [params, setParams] = useSearchParams();
  const set = (name: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    next.delete("offset");
    setParams(next, { replace: true });
  };
  return [params.get("biomarker") ?? "", params.get("retired") === "1",
          (code) => set("biomarker", code), (on) => set("retired", on ? "1" : "")];
}

export function BiomarkerFilters({ biomarker, retired, setBiomarker, setRetired }: {
  biomarker: string; retired: boolean; setBiomarker: (code: string) => void; setRetired: (on: boolean) => void;
}) {
  const biomarkers = useBiomarkers();
  return (
    <form className="mt-4 flex flex-wrap items-end gap-4" onSubmit={(e) => e.preventDefault()} aria-label="Filter">
      <div className="w-72 max-w-full">
        <SelectField label="Test" value={biomarker} onChange={(e) => setBiomarker(e.target.value)}
                     options={[["", "All tests"], ...(biomarkers.data ?? []).map((b): [string, string] => [b.code, b.name])]} />
      </div>
      <label className="flex min-h-10 items-center gap-2 font-semibold">
        <input type="checkbox" checked={retired} onChange={(e) => setRetired(e.target.checked)} className="size-5 accent-methylene" />
        Show retired too
      </label>
    </form>
  );
}

export function RangesPage() {
  const [biomarker, retired, setBiomarker, setRetired] = useBiomarkerFilter();
  const [offset, goTo] = useOffset();
  const [retiring, setRetiring] = useState<RangeAdmin | null>(null);
  const query = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset), include_retired: String(retired) });
  if (biomarker) query.set("biomarker", biomarker);
  const ranges = useQuery({
    queryKey: ["admin", "ranges", biomarker, retired, offset],
    queryFn: ({ signal }) => api<Page<RangeAdmin>>(`/reference-ranges?${query}`, { signal }),
    placeholderData: keepPreviousData,
  });
  const queryClient = useQueryClient();
  const announce = useAnnounce();
  const retire = useMutation({
    mutationFn: (range: RangeAdmin) => api<RangeAdmin>(`/reference-ranges/${range.id}/retire`, { method: "POST" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin", "ranges"] });
      announce("Range retired");
      setRetiring(null);
    },
  });

  return (
    <>
      <h1 className="text-3xl font-bold tracking-tight">Reference ranges</h1>
      <p className="mt-1 max-w-[72ch] text-muted">
        Adult ranges and critical limits. Limits are inclusive, except a cut-off, where the limit itself is
        high. To change a range, add the new one and choose the range it replaces: results already stored keep
        the range they were compared with.
      </p>
      <AddRange />
      <BiomarkerFilters biomarker={biomarker} retired={retired} setBiomarker={setBiomarker} setRetired={setRetired} />
      <div className="mt-4">
        {ranges.isPending && <Loading label="Loading ranges" />}
        {ranges.isError && <ErrorMessage error={ranges.error} retry={() => ranges.refetch()} />}
        {ranges.data && !ranges.data.items.length && <Empty title="No ranges match" />}
        {ranges.data && ranges.data.items.length > 0 && (
          <div className="overflow-x-auto surface">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-rule text-muted">
                <tr>
                  <th scope="col" className="px-4 py-2.5 font-semibold sm:px-5">Test</th>
                  <th scope="col" className="px-3 py-2.5 font-semibold">Sex</th>
                  <th scope="col" className="px-3 py-2.5 font-semibold">Ages</th>
                  <th scope="col" className="px-3 py-2.5 font-semibold">Reference</th>
                  <th scope="col" className="px-3 py-2.5 font-semibold">Critical</th>
                  <th scope="col" className="px-3 py-2.5 font-semibold">Source</th>
                  <th scope="col" className="px-3 py-2.5 font-semibold">Status</th>
                  <th scope="col" className="px-3 py-2.5 sm:pr-5"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody className="tabular">
                {ranges.data.items.map((r) => (
                  <tr key={r.id} className={`border-b border-rule align-top last:border-b-0 ${r.retired_at ? "text-muted" : ""}`}>
                    <th scope="row" className="px-4 py-3 font-semibold sm:px-5">{r.biomarker_code}</th>
                    <td className="px-3 py-3">{sexName(r.sex)}</td>
                    <td className="px-3 py-3 whitespace-nowrap">{ageBandText(r.age_min_years, r.age_max_years)}</td>
                    <td className="px-3 py-3 whitespace-nowrap">
                      {rangeText(r)}
                      {r.conventional_unit && (r.low !== null || r.high !== null) && (
                        <div className="text-muted">{rangeText(conventional(r))} {r.conventional_unit}</div>
                      )}
                    </td>
                    <td className="px-3 py-3 whitespace-nowrap">
                      {criticalText(r)}
                      {r.conventional_unit && (r.critical_low !== null || r.critical_high !== null) && (
                        <div className="text-muted">{criticalText(conventional(r))} {r.conventional_unit}</div>
                      )}
                    </td>
                    <td className="max-w-[28rem] px-3 py-3">
                      <details>
                        <summary className={`${SUMMARY} font-semibold text-methylene-deep`}><Chevron />Source</summary>
                        <p className="mt-1 text-muted">{r.source}</p>
                      </details>
                    </td>
                    <td className="px-3 py-3 whitespace-nowrap">
                      {r.retired_at ? `Retired ${formatDate(r.retired_at)}` : `Active since ${formatDate(r.valid_from)}`}
                    </td>
                    <td className="px-3 py-3 text-right sm:pr-5">
                      {!r.retired_at && (
                        <button type="button" onClick={() => { retire.reset(); setRetiring(r); }}
                                aria-label={`Retire ${r.biomarker_code} range ${r.id}`}
                                className="min-h-10 rounded-control border border-edge px-3 font-semibold hover:bg-mist">
                          Retire
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {ranges.data && <Pager label="Pages of ranges" offset={offset} total={ranges.data.total} pageSize={PAGE_SIZE} goTo={goTo} />}
      </div>
      <ConfirmDialog open={retiring !== null} title="Retire this range?" confirm="Retire range" pending={retire.isPending}
                     error={retire.error} onConfirm={() => retiring && retire.mutate(retiring)} onClose={() => setRetiring(null)}>
        {retiring && (
          <>
            {retiring.biomarker_code}, {sexName(retiring.sex).toLowerCase()}, {ageBandText(retiring.age_min_years, retiring.age_max_years)}:
            {" "}{rangeText(retiring)}. New results will no longer be compared with it; stored results keep it. It is
            refused if some adults would be left without a range: to change a range, add the new one instead.
          </>
        )}
      </ConfirmDialog>
    </>
  );
}

function AddRange() {
  const biomarkers = useBiomarkers();
  const [code, setCode] = useState("");
  // One change may add several ranges, as splitting "any sex" into men and women needs: the API
  // refuses to leave anyone without a range in between (D-056; Gemini review 28, R28-04).
  const [rows, setRows] = useState([0]);
  const nextRow = useRef(1);
  const active = useQuery({
    queryKey: ["admin", "ranges", code, false, "replaceable"],
    queryFn: ({ signal }) => api<Page<RangeAdmin>>(`/reference-ranges?biomarker=${code}&limit=100`, { signal }),
    enabled: code !== "",
  });
  const queryClient = useQueryClient();
  const announce = useAnnounce();
  const add = useMutation({
    mutationFn: (body: unknown) => api<RangeAdmin[]>("/reference-ranges", { method: "POST", json: body }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin", "ranges"] });
      announce("Range saved");
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    // Limits go as text, so "3.50" reaches the database exactly as typed, never as a float.
    const source = String(data.get("source")).trim();
    add.mutate({
      ranges: rows.map((n) => ({
        biomarker_code: code, sex: data.get(`sex-${n}`),
        age_min_years: Number(data.get(`age_min-${n}`)), age_max_years: Number(data.get(`age_max-${n}`)) + 1,
        low: optional(data, `low-${n}`), high: optional(data, `high-${n}`), high_is_cutoff: data.get(`cutoff-${n}`) === "on",
        critical_low: optional(data, `critical_low-${n}`), critical_high: optional(data, `critical_high-${n}`),
        conventional_unit: optional(data, `conventional_unit-${n}`), conventional_low: optional(data, `conventional_low-${n}`),
        conventional_high: optional(data, `conventional_high-${n}`),
        conventional_critical_low: optional(data, `conventional_critical_low-${n}`),
        conventional_critical_high: optional(data, `conventional_critical_high-${n}`),
        source,
      })),
      replaces: data.getAll("replaces").map(Number),
    }, { onSuccess: () => { form.reset(); setCode(""); setRows([0]); } });
  }

  return (
    <AddPanel title="Add or replace a range">
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="sm:col-span-2">
          <SelectField label="Test" name="biomarker" required value={code} onChange={(e) => setCode(e.target.value)}
                       options={[["", "Choose a test"], ...(biomarkers.data ?? []).map((b): [string, string] => [b.code, `${b.name} (${b.canonical_unit})`])]} />
        </div>
        {rows.map((n, index) => (
          <RangeFields key={n} n={n} title={rows.length > 1 ? `Range ${index + 1}` : undefined}
                       onRemove={index > 0 ? () => setRows(rows.filter((row) => row !== n)) : undefined} />
        ))}
        <div className="sm:col-span-2 lg:col-span-4">
          <button type="button" onClick={() => setRows([...rows, nextRow.current++])}
                  className="min-h-10 font-bold text-methylene-deep underline underline-offset-2">
            Add another range to this change
          </button>
          <p className="text-sm text-muted">For example, to split one range for both sexes into one for men and one for women.</p>
        </div>
        <div className="sm:col-span-2 lg:col-span-4">
          <TextField label="Source" hint="Required: the kit insert, guideline or SOP, and who supplied it." name="source"
                     required maxLength={2000} />
        </div>
        {code && active.data && active.data.items.length > 0 && (
          <fieldset className="sm:col-span-2 lg:col-span-4">
            <legend className="text-sm font-semibold">Replaces <span className="font-normal text-muted">(retired in the same change)</span></legend>
            {active.data.items.map((r) => (
              <label key={r.id} className="mt-1 flex min-h-10 items-center gap-2 tabular">
                <input type="checkbox" name="replaces" value={r.id} className="size-5 accent-methylene" />
                {sexName(r.sex)}, {ageBandText(r.age_min_years, r.age_max_years)}: {rangeText(r)}; critical {criticalText(r)}
                {r.conventional_unit && `; in ${r.conventional_unit}: ${rangeText(conventional(r))}, critical ${criticalText(conventional(r))}`}
              </label>
            ))}
          </fieldset>
        )}
        <div className="sm:col-span-2 lg:col-span-4">
          <SubmitButton pending={add.isPending}>Save range</SubmitButton>
          <Refusal error={add.error} />
        </div>
      </form>
    </AddPanel>
  );
}

const DECIMAL = { inputMode: "decimal" as const, pattern: "[0-9]*[.]?[0-9]+", title: "A number, such as 3.5", autoComplete: "off" };

/** A range's conventional-unit limits, in the shape the range formatters take. */
function conventional(r: RangeAdmin) {
  return { low: r.conventional_low, high: r.conventional_high, high_is_cutoff: r.high_is_cutoff,
           critical_low: r.conventional_critical_low, critical_high: r.conventional_critical_high };
}

/** One new range's fields, in a group of their own, so with several "Sex" names one range's. The
 *  group is always there, so adding a second range never clears what was typed in the first. */
function RangeFields({ n, title, onRemove }: { n: number; title?: string; onRemove?: () => void }) {
  return (
    <fieldset className={`grid gap-4 sm:col-span-2 sm:grid-cols-2 lg:col-span-4 lg:grid-cols-4 ${title ? "rounded-control border border-rule p-3" : ""}`}>
      <legend className={title ? "px-1 font-semibold" : "sr-only"}>{title ?? "New range"}</legend>
      <SelectField label="Sex" name={`sex-${n}`} options={SEX} defaultValue="any" />
      <div className="grid grid-cols-2 gap-2">
        <TextField label="From age" name={`age_min-${n}`} type="number" min={18} max={130} defaultValue={18} required />
        <TextField label="To age" name={`age_max-${n}`} type="number" min={18} max={130} defaultValue={130} required />
      </div>
      <TextField label="Low limit" hint="Empty if none." name={`low-${n}`} {...DECIMAL} />
      <TextField label="High limit" hint="Empty if none." name={`high-${n}`} {...DECIMAL} />
      <TextField label="Critical low" hint="At or below is critical." name={`critical_low-${n}`} {...DECIMAL} />
      <TextField label="Critical high" hint="At or above is critical." name={`critical_high-${n}`} {...DECIMAL} />
      <label className="flex min-h-10 items-center gap-2 font-semibold sm:col-span-2 lg:col-span-4">
        <input type="checkbox" name={`cutoff-${n}`} className="size-5 accent-methylene" />
        The high limit is a cut-off: the limit itself is already high (as for LDL &lt; 3.4)
      </label>
      <fieldset className="grid gap-4 sm:col-span-2 sm:grid-cols-2 lg:col-span-4 lg:grid-cols-4">
        <legend className="font-semibold">
          The same limits in a conventional unit <span className="font-normal text-muted">(optional)</span>
        </legend>
        <p className="text-sm text-muted sm:col-span-2 lg:col-span-4">
          As the guideline writes them, for lipids: NCEP gives 150 mg/dL for triglycerides, which 1.70 mmol/L
          only rounds. A result printed in this unit is compared with these limits as printed. Required when the
          range you replace has them.
        </p>
        <TextField label="Conventional unit" hint="Such as mg/dL." name={`conventional_unit-${n}`} maxLength={20} autoComplete="off" />
        <div className="hidden lg:block lg:col-span-3" />
        <TextField label="Low, in that unit" name={`conventional_low-${n}`} {...DECIMAL} />
        <TextField label="High, in that unit" name={`conventional_high-${n}`} {...DECIMAL} />
        <TextField label="Critical low, in that unit" name={`conventional_critical_low-${n}`} {...DECIMAL} />
        <TextField label="Critical high, in that unit" name={`conventional_critical_high-${n}`} {...DECIMAL} />
      </fieldset>
      {onRemove && title && (
        <button type="button" onClick={onRemove} className="min-h-10 justify-self-start font-bold text-critical underline underline-offset-2">
          Remove {title.toLowerCase()}
        </button>
      )}
    </fieldset>
  );
}
