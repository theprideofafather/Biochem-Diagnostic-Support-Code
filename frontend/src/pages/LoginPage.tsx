// The sign-in screen (WIREFRAMES §1). One message for a wrong email or password, so the form
// can't be used to find out which emails have accounts; the API's own message is shown, so a
// deactivated account is told so after the right password (D-162).

import { useState, type FormEvent } from "react";
import { Navigate } from "react-router";

import { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { DemoNotice, Wordmark } from "../components/AppShell";

export function LoginPage() {
  const { user, signIn, lastSignOut } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  if (user) return <Navigate to={user.role === "admin" ? "/admin/users" : "/"} replace />;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setPending(true);
    setError(null);
    try {
      await signIn(String(form.get("email")), String(form.get("password")));
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Signing in failed. Try again.");
    } finally {
      setPending(false);
    }
  }

  return (
    <main className="grid min-h-dvh lg:grid-cols-[minmax(0,1.15fr)_minmax(28rem,1fr)]">
      <Showcase />
      <div className="flex flex-col">
        <DemoNotice />
        <div className="grid flex-1 place-items-center px-4 py-10 sm:px-8">
          <div className="w-full max-w-[26rem] animate-rise">
            <h1 className="text-3xl font-bold tracking-tight">Sign in</h1>
            <p className="mt-2 text-muted">Use the account your lab administrator set up for you.</p>

            {lastSignOut === "expired" && !error && (
              <p className="mt-6 rounded-control border-l-4 border-info bg-info-wash px-3 py-2 text-sm text-info">
                Your session ended. Sign in again to carry on.
              </p>
            )}
            {lastSignOut === "access_changed" && !error && (
              <p className="mt-6 rounded-control border-l-4 border-info bg-info-wash px-3 py-2 text-sm text-info">
                Your own account changed. Sign in again to carry on.
              </p>
            )}
            {error && (
              <p role="alert" className="mt-6 rounded-control border-l-4 border-critical bg-critical-wash px-3 py-2 text-sm font-semibold text-critical">
                {error}
              </p>
            )}

            <form onSubmit={submit} className="surface mt-7 space-y-5 p-6 sm:p-7">
              <div>
                <label htmlFor="email" className="block font-semibold">Email</label>
                <input id="email" name="email" type="email" autoComplete="username" required autoFocus
                       className="mt-1.5 min-h-12 w-full rounded-control border border-edge bg-paper px-3.5" />
              </div>
              <div>
                <label htmlFor="password" className="block font-semibold">Password</label>
                <input id="password" name="password" type="password" autoComplete="current-password" required
                       className="mt-1.5 min-h-12 w-full rounded-control border border-edge bg-paper px-3.5" />
              </div>
              <button type="submit" disabled={pending}
                      className="min-h-12 w-full rounded-control bg-methylene px-4 font-bold text-paper shadow-[0_8px_20px_-10px_rgb(52_70_168/0.8)] hover:bg-methylene-deep disabled:opacity-70">
                {pending ? "Signing in…" : "Sign in"}
              </button>
            </form>
            <p className="mt-6 text-sm text-muted">
              Decision support only, not a diagnosis. This system holds synthetic and anonymised data.
            </p>
          </div>
        </div>
      </div>
    </main>
  );
}

// Three invented results on their reference intervals, as the app draws them: the markers settle
// into place once as the page opens. Decoration only; the words beside them say what it does.
const STRIPS = [
  { name: "Creatinine", value: "97 µmol/L", low: 24, high: 68, at: 47, marker: "bg-[#9fe0bd]" },
  { name: "HbA1c", value: "44 mmol/mol", low: 16, high: 58, at: 70, marker: "bg-[#f5cc6e]" },
  { name: "Potassium", value: "6.9 mmol/L", low: 30, high: 60, at: 90, marker: "bg-[#ff9cb6] ring-4 ring-[#ff9cb6]/30" },
];

function Showcase() {
  return (
    <section data-on-stain aria-label="About this system"
             className="relative overflow-hidden bg-stain px-6 py-8 text-paper sm:px-10 lg:flex lg:flex-col lg:justify-between lg:px-14 lg:py-12">
      <div aria-hidden="true"
           className="pointer-events-none absolute inset-0 bg-[radial-gradient(40rem_28rem_at_15%_110%,rgb(52_70_168/0.75),transparent),radial-gradient(30rem_20rem_at_100%_0%,rgb(201_208_245/0.12),transparent)]" />
      <Wordmark onStain className="relative text-base" />
      <div className="relative mt-8 max-w-[34rem] lg:mt-0">
        <p className="text-2xl leading-tight font-bold tracking-tight sm:text-3xl lg:text-[2.9rem] lg:leading-[1.08]">
          Reads the report. Checks every result. Follows the patient.
        </p>
        <p className="mt-4 max-w-[30rem] text-stain-soft">
          Biochemistry results from spreadsheets, PDFs and analyser slips, compared with each
          laboratory's reference ranges and followed over time, with every flag giving its reason.
        </p>
        <ul aria-hidden="true" className="mt-10 hidden space-y-5 sm:block">
          {STRIPS.map((strip, i) => (
            <li key={strip.name}>
              <div className="flex items-baseline justify-between text-sm">
                <span className="font-semibold">{strip.name}</span>
                <span className="tabular text-stain-soft">{strip.value}</span>
              </div>
              <div className="relative mt-2 h-2.5 rounded-full bg-paper/10">
                <div className="absolute inset-y-0 rounded-full bg-[#9fe0bd]/30 shadow-[inset_0_0_0_1px_rgb(159_224_189/0.55)]"
                     style={{ left: `${strip.low}%`, width: `${strip.high - strip.low}%` }} />
                <div className={`absolute top-1/2 size-4 -translate-x-1/2 -translate-y-1/2 animate-settle rounded-full ${strip.marker}`}
                     style={{ left: `${strip.at}%`, animationDelay: `${250 + i * 140}ms` }} />
              </div>
            </li>
          ))}
        </ul>
      </div>
      <p className="relative mt-10 hidden text-sm text-stain-soft lg:block">
        Final-year project, Department of Computer Science, LAUTECH.
      </p>
    </section>
  );
}
