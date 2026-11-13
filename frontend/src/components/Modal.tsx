// A modal on the browser's own <dialog> element: the browser makes the page
// inert, keeps focus inside, closes on Esc and returns focus to the button that opened it, so
// none of that is rebuilt here.

import { useEffect, useRef, type ReactNode } from "react";

interface Props {
  open: boolean;
  onClose: () => void;
  titleId: string;
  children: ReactNode;
}

export function Modal({ open, onClose, titleId, children }: Props) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog ref={ref} aria-labelledby={titleId} onClose={onClose}
            className="m-auto w-[min(32rem,calc(100vw-2rem))] rounded-panel border-0 bg-paper p-0 text-ink shadow-[0_30px_70px_-24px_rgb(30_42_107/0.55)] forced-colors:border">
      {open && children}
    </dialog>
  );
}
