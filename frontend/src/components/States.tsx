// Every list has a loading state, an error message and an empty state: no blank screens
// (WIREFRAMES, rules for every screen).

import type { ReactNode } from "react";

import { ApiError } from "../api/client";

export function Loading({ label }: { label: string }) {
  // A progress element, not a live region: "Loading…" announcements are noise (accessibility §8).
  return (
    <div className="flex items-center gap-3 py-10 text-muted">
      <progress aria-label={label} className="h-1.5 w-40 accent-methylene" />
      <span>{label}</span>
    </div>
  );
}

export function ErrorMessage({ error, retry }: { error: unknown; retry?: () => void }) {
  const message = error instanceof ApiError ? error.message : "Something went wrong while loading this.";
  return (
    <div role="alert" className="my-6 rounded-control border-l-4 border-critical bg-critical-wash px-4 py-3 text-critical">
      <p className="font-semibold">{message}</p>
      {retry && (
        <button type="button" onClick={retry} className="mt-2 font-semibold underline underline-offset-2">
          Try again
        </button>
      )}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-panel border border-dashed border-edge bg-paper/60 px-6 py-10 text-center">
      <p className="text-lg font-semibold">{title}</p>
      {children && <div className="mt-1 text-muted">{children}</div>}
    </div>
  );
}
