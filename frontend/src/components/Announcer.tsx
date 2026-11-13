// One polite live region (ARIA) for the whole app: a short
// confirmation such as "Flag acknowledged" is shown at the foot of the screen and read out once.

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";

const AnnounceContext = createContext<(message: string) => void>(() => {});

export function AnnouncerProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState("");
  const timer = useRef<number | undefined>(undefined);

  const announce = useCallback((text: string) => {
    window.clearTimeout(timer.current);
    setMessage("");
    // A fresh node each time, a moment later, so the same words twice are read twice.
    window.setTimeout(() => setMessage(text), 60);
    timer.current = window.setTimeout(() => setMessage(""), 5000);
  }, []);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  return (
    <AnnounceContext.Provider value={announce}>
      {children}
      <div role="status" aria-live="polite"
           className="pointer-events-none fixed inset-x-0 bottom-6 z-50 flex justify-center px-4">
        {message && (
          <p className="rounded-control bg-ink px-4 py-2.5 text-sm font-semibold text-paper shadow-lg">{message}</p>
        )}
      </div>
    </AnnounceContext.Provider>
  );
}

export function useAnnounce() {
  return useContext(AnnounceContext);
}
