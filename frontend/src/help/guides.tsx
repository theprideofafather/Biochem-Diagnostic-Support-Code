// The user guides (D-097), shown in the app (D-099). The Markdown in docs/user-guide is the one
// source: the build copies it into this file's chunk, so the app and the repository can never show
// different guides. This module, with the Markdown reader, loads only when a guide is opened.

import Markdown, { slugify } from "markdown-to-jsx/react";
import type { ComponentProps, ReactNode } from "react";
import { Link } from "react-router";

import overview from "../../../docs/user-guide/README.md?raw";
import clinician from "../../../docs/user-guide/CLINICIAN.md?raw";
import labScientist from "../../../docs/user-guide/LAB_SCIENTIST.md?raw";
import admin from "../../../docs/user-guide/ADMIN.md?raw";

export const GUIDE_TEXT: Record<string, string> = {
  overview, clinician, "lab-scientist": labScientist, admin,
};

/** A link between guides ("CLINICIAN.md") becomes the guide's address in the app. */
const FILE_TO_GUIDE: Record<string, string> = {
  "README.md": "overview", "CLINICIAN.md": "clinician", "LAB_SCIENTIST.md": "lab-scientist", "ADMIN.md": "admin",
};

/** The guide's sections, for the contents list: its "## " headings, with the ids the reader gives them. */
export function sections(text: string): { id: string; title: string }[] {
  return [...text.matchAll(/^## (.+)$/gm)].map((m) => {
    const title = m[1]!.replace(/\*\*|`/g, "").trim();
    return { id: slugify(m[1]!), title };
  });
}

function GuideLink({ href = "", children, ...rest }: ComponentProps<"a">) {
  const [file = "", section] = href.split("#");
  const guide = FILE_TO_GUIDE[file];
  // A link to a section of another guide keeps its section (Gemini review 41, R41-01).
  if (guide) return <Link to={`/help/${guide}${section ? `#${section}` : ""}`} className={LINK}>{children}</Link>;
  if (href.startsWith("#")) return <a href={href} className={LINK} {...rest}>{children}</a>;
  return <a href={href} className={LINK} target="_blank" rel="noreferrer" {...rest}>{children}</a>;
}

const LINK = "font-semibold text-methylene-deep underline underline-offset-2 hover:text-methylene";

function Table({ children }: { children?: ReactNode }) {
  return (
    <div className="my-5 overflow-x-auto rounded-control border border-rule">
      <table className="w-full min-w-[32rem] text-left text-[0.95rem]">{children}</table>
    </div>
  );
}

// Each Markdown element drawn in the app's own type and colours.
const OVERRIDES = {
  h1: { props: { className: "text-3xl font-bold tracking-tight text-balance" } },
  h2: { props: { className: "mt-12 scroll-mt-6 text-2xl font-bold tracking-tight" } },
  h3: { props: { className: "mt-8 scroll-mt-6 text-lg font-bold" } },
  p: { props: { className: "mt-3 max-w-[72ch] leading-relaxed" } },
  ul: { props: { className: "mt-3 max-w-[72ch] list-disc space-y-1.5 pl-6 marker:text-methylene" } },
  ol: { props: { className: "mt-3 max-w-[72ch] list-decimal space-y-2 pl-6 marker:font-bold marker:text-methylene" } },
  li: { props: { className: "pl-1 leading-relaxed [&>ul]:mt-1.5 [&>ol]:mt-1.5" } },
  strong: { props: { className: "font-bold text-ink" } },
  code: { props: { className: "rounded-[4px] bg-mist px-1 py-0.5 text-[0.9em]" } },
  blockquote: { props: { className: "my-5 max-w-[72ch] rounded-control border-l-4 border-methylene bg-methylene-wash px-4 py-1 [&>p]:mt-2 [&>p:last-child]:mb-2" } },
  hr: { props: { className: "my-10 border-rule" } },
  table: { component: Table },
  thead: { props: { className: "bg-mist" } },
  th: { props: { className: "border-b border-rule px-3 py-2 align-bottom font-bold" } },
  td: { props: { className: "border-b border-rule px-3 py-2.5 align-top [tr:last-child_&]:border-b-0" } },
  a: { component: GuideLink },
};

export function Guide({ text }: { text: string }) {
  return (
    <Markdown options={{ overrides: OVERRIDES, disableParsingRawHTML: true, forceBlock: true }}>
      {text}
    </Markdown>
  );
}
