// The status label shown on a result or flag, such as "Critical" or "Normal".

import type { StatusLook } from "../lib/format";

const TONE = {
  critical: "bg-critical-wash text-critical border-critical",
  abnormal: "bg-abnormal-wash text-abnormal border-abnormal",
  info: "bg-info-wash text-info border-info",
  normal: "bg-normal-wash text-normal border-normal",
  none: "bg-none-wash text-none border-none",
} as const;

/** A status as a word and a symbol on its colour, so it reads in black and white, to colour-blind
 * users and to screen readers alike (WIREFRAMES, "Severity is never colour alone"). Critical
 * statuses get a heavier edge, so they stand out even in a long list. */
export function StatusTag({ look, className = "" }: { look: StatusLook; className?: string }) {
  const edge = look.tone === "critical" ? "border-l-4" : "border-l-2";
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-[4px] py-0.5 pr-2 pl-1.5 text-sm font-semibold whitespace-nowrap ${edge} ${TONE[look.tone]} ${className}`}>
      {look.symbol && <span aria-hidden="true" className="text-xs leading-none">{look.symbol}</span>}
      {look.label}
    </span>
  );
}
