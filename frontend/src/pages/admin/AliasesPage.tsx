// Aliases (WIREFRAMES §7, FR-ADM-3): the other names a test is printed under, such as "SGPT" for
// ALT. A name that keeps landing in the review queue as unknown is added here. "Measured as" is for
// a name that reports something else, such as BUN, urea nitrogen, converted to urea (D-011).

import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router";

import { api } from "../../api/client";
import type { Alias } from "../../api/types";
import { useAnnounce } from "../../components/Announcer";
import { Refusal, SelectField, SubmitButton, TextField } from "../../components/Form";
import { Empty, ErrorMessage, Loading } from "../../components/States";
import { useBiomarkers } from "./RangesPage";

export function AliasesPage() {
  const biomarkers = useBiomarkers();
  const [params, setParams] = useSearchParams();
  const code = params.get("biomarker") ?? "";
  const biomarker = biomarkers.data?.find((b) => b.code === code);

  return (
    <>
      <h1 className="text-3xl font-bold tracking-tight">Aliases</h1>
      <p className="mt-1 max-w-[72ch] text-muted">
        The names a test may be printed under. A name the parser doesn't know sends its results to the review queue;
        add it here and later uploads will read it.
      </p>
      <div className="mt-4 w-80 max-w-full">
        <SelectField label="Test" value={code} onChange={(e) => setParams(e.target.value ? { biomarker: e.target.value } : {}, { replace: true })}
                     options={[["", "Choose a test"], ...(biomarkers.data ?? []).map((b): [string, string] => [b.code, b.name])]} />
      </div>
      {biomarkers.isError && <ErrorMessage error={biomarkers.error} retry={() => biomarkers.refetch()} />}
      {/* Keyed, so a "measured as" chosen for one test is never sent for the next (Gemini review 28, R28-01). */}
      {biomarker ? <AliasList key={biomarker.id} biomarkerId={biomarker.id} name={biomarker.name} />
        : biomarkers.isSuccess && (
          <div className="mt-6">
            {/* Never a blank page below the menu: it says what choosing a test does (D-152). */}
            <Empty title="Choose a test to see its names">
              The names it may be printed under are listed, and a new one can be added there.
            </Empty>
          </div>
        )}
    </>
  );
}

function AliasList({ biomarkerId, name }: { biomarkerId: number; name: string }) {
  const aliases = useQuery({
    queryKey: ["admin", "aliases", biomarkerId],
    queryFn: ({ signal }) => api<Alias[]>(`/biomarkers/${biomarkerId}/aliases`, { signal }),
  });
  const [measuredAs, setMeasuredAs] = useState("standard");
  const queryClient = useQueryClient();
  const announce = useAnnounce();
  const add = useMutation({
    mutationFn: (body: { alias: string; measured_as: string }) =>
      api<Alias>(`/biomarkers/${biomarkerId}/aliases`, { method: "POST", json: body }),
    onSuccess: (saved) => {
      queryClient.invalidateQueries({ queryKey: ["admin", "aliases", biomarkerId] });
      announce(`“${saved.alias}” added`);
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const alias = String(new FormData(form).get("alias")).trim();
    add.mutate({ alias, measured_as: measuredAs.trim() || "standard" }, { onSuccess: () => form.reset() });
  }

  // The kinds already in use, so a new one is chosen, not mistyped.
  const kinds = [...new Set(["standard", ...(aliases.data ?? []).map((a) => a.measured_as)])];
  return (
    <section aria-labelledby="aliases" className="mt-6 surface p-4 sm:p-5">
      <h2 id="aliases" className="text-lg font-bold">Names for {name}</h2>
      {aliases.isPending && <Loading label="Loading aliases" />}
      {aliases.isError && <ErrorMessage error={aliases.error} retry={() => aliases.refetch()} />}
      {aliases.data && !aliases.data.length && <Empty title="No aliases yet" />}
      {aliases.data && aliases.data.length > 0 && (
        <ul className="mt-2 flex flex-wrap gap-2">
          {aliases.data.map((a) => (
            <li key={a.id} className="rounded-control border border-rule bg-bench px-2.5 py-1 text-sm">
              <span className="font-semibold whitespace-pre">{a.alias}</span>
              {a.measured_as !== "standard" && <span className="text-muted"> · measured as {a.measured_as.replace(/_/g, " ")}</span>}
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={submit} className="mt-5 grid gap-4 border-t border-rule pt-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
        <TextField label="New name" hint="As printed. Capitals and extra spaces are ignored; other characters must match." name="alias" required maxLength={200} autoComplete="off" />
        <SelectField label="Measured as" hint="“standard” unless the name reports something else." value={measuredAs}
                     onChange={(e) => setMeasuredAs(e.target.value)} options={kinds.map((k): [string, string] => [k, k.replace(/_/g, " ")])} />
        <SubmitButton pending={add.isPending}>Add name</SubmitButton>
        <div className="sm:col-span-3"><Refusal error={add.error} /></div>
      </form>
    </section>
  );
}
