// Previous and next through a long list, with where the reader is: "51–100 of 240".

import { useEffect } from "react";
import { useSearchParams } from "react-router";

/** The page offset kept in the address, so the back button and a shared link keep the page. */
export function useOffset(): [number, (next: number) => void] {
  const [params, setParams] = useSearchParams();
  const offset = Math.max(Math.trunc(Number(params.get("offset") ?? 0)) || 0, 0); // an edited address can't send -5 or 2.5
  function goTo(next: number) {
    const updated = new URLSearchParams(params);
    if (next > 0) updated.set("offset", String(next));
    else updated.delete("offset");
    setParams(updated);
  }
  return [offset, goTo];
}

/** Render only once the list has loaded: `total` must be the real count. */
export function Pager({ label, offset, total, pageSize, goTo }: {
  label: string; offset: number; total: number; pageSize: number; goTo: (offset: number) => void;
}) {
  // Rejecting or acknowledging the last item on the last page empties it. Step back to the last
  // page that still has items, rather than strand the reader on an empty one (Gemini review 27, R27-01).
  const past = offset > 0 && offset >= total;
  const lastPage = Math.max(Math.ceil(total / pageSize) - 1, 0) * pageSize;
  useEffect(() => {
    if (past) goTo(lastPage);
  }, [past, lastPage, goTo]);
  if (total <= pageSize && offset === 0) return null;
  return (
    <nav aria-label={label} className="mt-4 flex items-center gap-3">
      <PageButton disabled={offset === 0} onClick={() => goTo(Math.max(offset - pageSize, 0))}>
        Previous
      </PageButton>
      <span className="text-sm text-muted tabular">
        {offset + 1}–{Math.min(offset + pageSize, total)} of {total}
      </span>
      <PageButton disabled={offset + pageSize >= total} onClick={() => goTo(offset + pageSize)}>
        Next
      </PageButton>
    </nav>
  );
}

function PageButton({ disabled, onClick, children }: { disabled: boolean; onClick: () => void; children: string }) {
  return (
    <button type="button" disabled={disabled} onClick={onClick}
            className="min-h-10 rounded-control border border-edge bg-paper px-3 font-semibold disabled:opacity-50">
      {children}
    </button>
  );
}
