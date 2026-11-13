// The frame around every signed-in screen: the app's name, the navigation for the user's role,
// and signing out.

import { NavLink, Outlet, useLocation } from "react-router";

import type { Role } from "../api/types";
import { CAN, useAuth } from "../auth/AuthContext";

interface NavItem {
  to: string;
  label: string;
  allowed: (role: Role) => boolean;
}

// Navigation shows only the screens the signed-in role may use (WIREFRAMES, screen map), grouped
// by the work they belong to so an administrator's six screens don't read as one long list.
const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Results", items: [
    { to: "/", label: "Flag queue", allowed: CAN.seePatients },
    { to: "/patients", label: "Patients", allowed: CAN.seePatients },
  ] },
  { group: "Incoming reports", items: [
    { to: "/upload", label: "Upload", allowed: CAN.upload },
    { to: "/review", label: "Review queue", allowed: CAN.upload },
  ] },
  { group: "Administration", items: [
    { to: "/admin/users", label: "Users", allowed: CAN.administer },
    { to: "/admin/ranges", label: "Reference ranges", allowed: CAN.administer },
    { to: "/admin/thresholds", label: "Thresholds", allowed: CAN.administer },
    { to: "/admin/aliases", label: "Aliases", allowed: CAN.administer },
    { to: "/admin/rules", label: "Comment rules", allowed: CAN.administer },
    { to: "/admin/audit", label: "Audit log", allowed: CAN.administer },
  ] },
  // Every role has a guide (D-099); the link opens the one for the person signed in.
  { group: "Help", items: [
    { to: "/help", label: "User guide", allowed: () => true },
  ] },
];

const ROLE_NAME: Record<Role, string> = {
  admin: "Admin",
  lab_scientist: "Lab scientist",
  clinician: "Clinician",
};

/** On a hosted copy for reviewers (built with VITE_DEMO=1), every screen says the data is invented
 *  (D-101). Nothing shows in a normal build. */
export function DemoNotice() {
  if (import.meta.env.VITE_DEMO !== "1") return null;
  return (
    <p className="relative bg-abnormal-wash px-4 py-2 text-center text-sm font-semibold text-abnormal sm:px-6">
      Demonstration copy: every patient and result here is invented.
    </p>
  );
}

/** The mark: a reference interval (the band) with a result inside it, as the app draws them. */
export function Wordmark({ className = "", onStain = false }: { className?: string; onStain?: boolean }) {
  return (
    <span className={`inline-flex items-center gap-2.5 font-bold tracking-tight ${className}`}>
      <svg width="30" height="30" viewBox="0 0 32 32" aria-hidden="true">
        <rect width="32" height="32" rx="9" fill={onStain ? "#fff" : "var(--color-methylene)"} />
        <rect x="5" y="14" width="22" height="4" rx="2" fill={onStain ? "var(--color-stain)" : "#fff"} opacity=".35" />
        <rect x="10" y="12.5" width="10" height="7" rx="2" fill={onStain ? "var(--color-methylene)" : "#fff"} />
        <path d="M22.5 6.5l3.2 5.2h-6.4z" fill={onStain ? "var(--color-methylene)" : "#fff"} />
      </svg>
      Biochem Diagnostic Support
    </span>
  );
}

export function AppShell() {
  const { user, signOut } = useAuth();
  const { pathname } = useLocation();
  if (!user) return null;
  const groups = NAV.map((g) => ({ ...g, items: g.items.filter((item) => item.allowed(user.role)) }))
    .filter((g) => g.items.length);

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[16rem_minmax(0,1fr)]">
      <a href="#main" className="sr-only-focusable z-50 rounded-control bg-methylene px-3 py-2 font-semibold text-paper">
        Skip to content
      </a>
      {/* The rail: a column of stain on a wide screen, a band across the top on a narrow one. */}
      <header data-on-stain className="flex flex-wrap items-center gap-x-6 gap-y-2 bg-stain px-4 pt-3 text-paper sm:px-6 lg:sticky lg:top-0 lg:h-dvh lg:flex-col lg:flex-nowrap lg:items-stretch lg:gap-0 lg:overflow-y-auto lg:px-0 lg:pt-0">
        <Wordmark onStain className="text-[0.95rem] leading-tight lg:px-5 lg:pt-6" />
        {/* Once in the page: beside the name on a narrow screen, at the foot of the rail on a wide one. */}
        <div className="ml-auto flex items-center gap-3 text-sm lg:order-last lg:ml-0 lg:border-t lg:border-paper/15 lg:px-5 lg:py-5">
          <UserName name={user.full_name} role={user.role} />
          <SignOut onClick={() => signOut()} />
        </div>
        <nav aria-label="Main" className="-mx-2 w-[calc(100%+1rem)] overflow-x-auto pb-2 lg:mx-0 lg:mt-8 lg:w-auto lg:flex-1 lg:px-3">
          <ul className="flex gap-1 lg:block lg:space-y-6">
            {groups.map((group) => (
              <li key={group.group} className="lg:block">
                <span className="hidden px-3 pb-1.5 text-sm font-semibold text-stain-soft lg:block">{group.group}</span>
                <ul className="flex gap-1 lg:block lg:space-y-0.5">
                  {group.items.map((item) => (
                    <li key={item.to}>
                      <NavLink to={item.to} end={item.to === "/"}
                               className={({ isActive }) =>
                                 `group relative flex items-center gap-2.5 rounded-control px-3 py-2.5 text-sm font-semibold whitespace-nowrap ${isActive
                                   ? "bg-paper/12 text-paper"
                                   : "text-stain-soft hover:bg-paper/8 hover:text-paper"}`}>
                        {({ isActive }) => (
                          <>
                            {/* The marker a result has on an interval strip, here marking where you are. */}
                            <span aria-hidden="true"
                                  className={`h-4 w-[3px] rounded-full transition-all duration-200 ${isActive
                                    ? "bg-paper" : "bg-transparent group-hover:bg-stain-soft/50"}`} />
                            {item.label}
                          </>
                        )}
                      </NavLink>
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </nav>
      </header>
      <main id="main" tabIndex={-1}
            className="relative min-w-0 overflow-x-clip outline-none before:pointer-events-none before:absolute before:inset-x-0 before:top-0 before:h-72 before:bg-[radial-gradient(60rem_18rem_at_85%_-4rem,rgb(52_70_168/0.13),transparent)]">
        <DemoNotice />
        {/* Keyed on the address, so each screen rises into place once as it opens. */}
        <div key={pathname} className="relative mx-auto max-w-[84rem] animate-rise px-4 py-8 sm:px-6 lg:px-10 lg:py-10">
          <Outlet />
        </div>
      </main>
    </div>
  );
}

function UserName({ name, role }: { name: string; role: Role }) {
  return (
    <span className="min-w-0 flex-1 text-right leading-tight lg:text-left">
      {/* A long name wraps rather than being cut off: it is who is signed in (D-151). */}
      <span className="block font-semibold text-pretty break-words text-paper">{name}</span>
      <span className="block text-stain-soft">{ROLE_NAME[role]}</span>
    </span>
  );
}

function SignOut({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" onClick={onClick}
            className="min-h-10 shrink-0 rounded-control border border-paper/40 px-3 font-semibold text-paper hover:border-paper hover:bg-paper/10">
      Sign out
    </button>
  );
}
