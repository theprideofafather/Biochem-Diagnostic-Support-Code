// "Are you sure?" for a change that can't be undone from the screen. Cancel has the focus, so a
// stray Enter never confirms; the API's refusal, if any, is shown in its own words.

import { useId, type ReactNode } from "react";

import { Refusal } from "./Form";
import { Modal } from "./Modal";

export function ConfirmDialog({ open, title, confirm, pending, error, onConfirm, onClose, children }: {
  open: boolean; title: string; confirm: string; pending: boolean; error: unknown;
  onConfirm: () => void; onClose: () => void; children: ReactNode;
}) {
  const titleId = useId();
  return (
    <Modal open={open} onClose={onClose} titleId={titleId}>
      <div className="p-6">
        <h2 id={titleId} className="text-lg font-bold">{title}</h2>
        <p className="mt-2 text-muted">{children}</p>
        <Refusal error={error} />
        <div className="mt-6 flex flex-wrap justify-end gap-3">
          <button type="button" onClick={onClose} autoFocus
                  className="min-h-11 rounded-control border border-edge px-4 font-semibold hover:bg-mist">
            Cancel
          </button>
          <button type="button" disabled={pending} onClick={onConfirm}
                  className="min-h-11 rounded-control bg-critical px-4 font-bold text-paper disabled:opacity-70">
            {pending ? "Working…" : confirm}
          </button>
        </div>
      </div>
    </Modal>
  );
}
