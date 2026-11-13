// The sign on every "Source", "Show the values as a table" and similar disclosure (D-152): a
// chevron that points right when closed and turns down when open (index.css, .chevron), in place
// of the browser's own triangle, which looked different in every browser.

/** The classes a disclosure's summary line takes with a chevron: the browser's triangle hidden. */
export const SUMMARY = "inline-flex cursor-pointer list-none items-center gap-1.5 [&::-webkit-details-marker]:hidden";

export default function Chevron({ className = "size-3.5" }: { className?: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 16 16" className={`chevron shrink-0 ${className}`}
         fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M6 3.5 10.5 8 6 12.5" />
    </svg>
  );
}
