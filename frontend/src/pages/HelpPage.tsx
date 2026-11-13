// The user guide inside the app (D-099): the guide for your own role opens first, and the overview
// and the other roles' guides are a click away. The guides and the Markdown reader are fetched only
// when this page opens, through a query as the chart's code is (D-091), so a failed download shows
// an error with "Try again" rather than a blank page.

import { useEffect } from "react";
import { queryOptions, useQuery } from "@tanstack/react-query";
import { Navigate, NavLink, useParams } from "react-router";

import type { Role } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Empty, ErrorMessage, Loading } from "../components/States";

const GUIDES: { id: string; label: string; role?: Role }[] = [
  { id: "overview", label: "Start here" },
  { id: "clinician", label: "Clinicians", role: "clinician" },
  { id: "lab-scientist", label: "Lab scientists", role: "lab_scientist" },
  { id: "admin", label: "Administrators", role: "admin" },
];

const guideCode = queryOptions({
  queryKey: ["guide-code"],
  queryFn: () => import("../help/guides"),
  staleTime: Infinity,
  structuralSharing: false,
});

export function HelpPage() {
  const { user } = useAuth();
  const { guide } = useParams();
  const code = useQuery(guideCode);
  // A link from the end of one guide to another opens the new one at its top.
  // A block body: newer browsers' scrollIntoView returns a promise, which React would take for a cleanup.
  useEffect(() => {
    document.getElementById("main")?.scrollIntoView?.({ block: "start" });
  }, [guide]);

  if (!user) return null;
  const own = GUIDES.find((g) => g.role === user.role)!;
  if (!guide) return <Navigate to={`/help/${own.id}`} replace />;
  if (!GUIDES.some((g) => g.id === guide)) {
    return <Empty title="There is no guide at this address."><NavLinkToOwn id={own.id} /></Empty>;
  }

  const text = code.data?.GUIDE_TEXT[guide];
  return (
    <>
      <p className="font-semibold text-muted">User guide</p>
      <nav aria-label="Guides" className="mt-2 -mx-1 overflow-x-auto pb-1">
        <ul className="flex gap-2 px-1">
          {GUIDES.map((g) => (
            <li key={g.id}>
              <NavLink to={`/help/${g.id}`}
                       className={({ isActive }) => `flex min-h-10 items-center gap-2 rounded-full px-4 text-sm font-semibold whitespace-nowrap ${isActive
                         ? "bg-methylene text-paper shadow-[0_6px_16px_-8px_rgb(52_70_168/0.9)]"
                         : "bg-paper text-ink shadow-surface hover:bg-mist"}`}>
                {g.label}
                {g.role === user.role && <span className="rounded-full bg-paper/20 px-2 text-xs ring-1 ring-current/30">yours</span>}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>

      <div className="mt-8">
        {code.isPending && <Loading label="Loading the guide" />}
        {code.isError && <ErrorMessage error={code.error} retry={() => code.refetch()} />}
        {code.data && text && (
          <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_15rem]">
            <article className="surface min-w-0 px-5 py-7 sm:px-9 sm:py-9">
              <code.data.Guide text={text} />
            </article>
            <Contents items={code.data.sections(text)} />
          </div>
        )}
      </div>
    </>
  );
}

function Contents({ items }: { items: { id: string; title: string }[] }) {
  if (items.length < 3) return null;
  return (
    <nav aria-label="On this page" className="hidden xl:block">
      <div className="sticky top-8">
        <p className="text-sm font-bold text-muted">On this page</p>
        <ul className="mt-3 space-y-1 border-l-2 border-rule">
          {items.map((item) => (
            <li key={item.id}>
              <a href={`#${item.id}`}
                 className="-ml-0.5 block border-l-2 border-transparent py-1 pl-3 text-sm text-muted hover:border-methylene hover:text-ink">
                {item.title}
              </a>
            </li>
          ))}
        </ul>
      </div>
    </nav>
  );
}

function NavLinkToOwn({ id }: { id: string }) {
  return <NavLink to={`/help/${id}`} className="font-semibold text-methylene-deep underline underline-offset-2">Open your guide</NavLink>;
}
