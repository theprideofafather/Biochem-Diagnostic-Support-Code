// The pieces every admin form is made of, so labels, hints and errors look and behave the same on
// every screen (accessible forms: a real label for every control, help text linked
// with aria-describedby, errors in a live region, submit never greyed out to block validation).

import { useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";

import { ApiError } from "../api/client";

const CONTROL = "mt-1 min-h-10 w-full rounded-control border border-edge bg-paper px-2.5";

export function Field({ label, hint, children }: {
  label: string; hint?: string; children: (id: string, describedBy?: string) => ReactNode;
}) {
  const id = useId();
  const hintId = useId();
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-semibold">{label}</label>
      {hint && <p id={hintId} className="text-xs text-muted">{hint}</p>}
      {children(id, hint ? hintId : undefined)}
    </div>
  );
}

export function TextField({ label, hint, ...input }: { label: string; hint?: string } & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <Field label={label} hint={hint}>
      {(id, describedBy) => <input id={id} aria-describedby={describedBy} className={CONTROL} {...input} />}
    </Field>
  );
}

export function SelectField({ label, hint, options, ...select }: {
  label: string; hint?: string; options: [string, string][];
} & SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <Field label={label} hint={hint}>
      {(id, describedBy) => (
        <select id={id} aria-describedby={describedBy} className={CONTROL} {...select}>
          {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
        </select>
      )}
    </Field>
  );
}

/** What the API said when it refused a change, in its own words: they name the rule broken. */
export function Refusal({ error }: { error: unknown }) {
  return (
    <div aria-live="polite">
      {error ? (
        <p role="alert" className="mt-3 rounded-control border-l-4 border-critical bg-critical-wash px-3 py-2 text-sm font-semibold text-critical">
          {error instanceof ApiError ? error.message : "The change could not be saved."}
        </p>
      ) : null}
    </div>
  );
}

export function SubmitButton({ pending, children, pendingText = "Saving…" }: { pending: boolean; children: string; pendingText?: string }) {
  return (
    <button type="submit" disabled={pending}
            className="min-h-10 rounded-control bg-methylene px-4 font-bold text-paper hover:bg-methylene-deep disabled:opacity-70">
      {pending ? pendingText : children}
    </button>
  );
}

/** A panel holding an add form, closed until asked for, so the list stays the first thing seen. */
export function AddPanel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <details className="mt-4 surface open:pb-5 [&>summary]:list-none">
      <summary className="flex min-h-11 cursor-pointer items-center px-4 font-bold text-methylene-deep sm:px-5">
        <span aria-hidden="true" className="mr-2">+</span>{title}
      </summary>
      <div className="px-4 sm:px-5">{children}</div>
    </details>
  );
}

/** The value from a form field, or null when left empty. */
export function optional(form: FormData, name: string): string | null {
  const value = String(form.get(name) ?? "").trim();
  return value === "" ? null : value;
}
