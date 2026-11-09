// The app's screens and who may open each: the address of every page, the guard that sends a user
// without the right role elsewhere, and how data from the API is fetched and refreshed.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes, useLocation, useParams } from "react-router";
import type { ReactNode } from "react";

import { ApiError } from "./api/client";
import type { Role } from "./api/types";
import { AuthProvider, CAN, useAuth } from "./auth/AuthContext";
import { AnnouncerProvider } from "./components/Announcer";
import { AppShell } from "./components/AppShell";
import { FlagQueuePage } from "./pages/FlagQueuePage";
import { HelpPage } from "./pages/HelpPage";
import { AliasesPage } from "./pages/admin/AliasesPage";
import { AuditPage } from "./pages/admin/AuditPage";
import { RangesPage } from "./pages/admin/RangesPage";
import { RulesPage } from "./pages/admin/RulesPage";
import { ThresholdsPage } from "./pages/admin/ThresholdsPage";
import { UsersPage } from "./pages/admin/UsersPage";
import { LoginPage } from "./pages/LoginPage";
import { NotFound } from "./pages/NotFound";
import { PatientOverviewPage } from "./pages/PatientOverviewPage";
import { PatientsPage } from "./pages/PatientsPage";
import { ReportPage } from "./pages/ReportPage";
import { ReviewQueuePage } from "./pages/ReviewQueuePage";
import { UploadPage } from "./pages/UploadPage";

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // A refused or missing record won't appear by asking again; a dropped connection might.
        retry: (count, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2,
        refetchOnWindowFocus: true, // the queue is fresh when a user comes back to the tab
        staleTime: 15_000,
      },
    },
  });
}

/** Only signed-in users with an allowed role see the page; others are sent where they belong. */
function Guard({ allowed, children }: { allowed: (role: Role) => boolean; children: ReactNode }) {
  const { user } = useAuth();
  const location = useLocation();
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (!allowed(user.role)) return <Navigate to={user.role === "admin" ? "/admin/users" : "/"} replace />;
  return children;
}

const anyone = () => true;

const ADMIN_PAGES: Record<string, () => ReactNode> = {
  users: UsersPage, ranges: RangesPage, thresholds: ThresholdsPage, aliases: AliasesPage, rules: RulesPage, audit: AuditPage,
};

function AdminSection() {
  const Section = ADMIN_PAGES[useParams().section ?? ""];
  return Section ? <Section /> : <NotFound />;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<Guard allowed={anyone}><AppShell /></Guard>}>
        <Route index element={<Guard allowed={CAN.seePatients}><FlagQueuePage /></Guard>} />
        <Route path="patients" element={<Guard allowed={CAN.seePatients}><PatientsPage /></Guard>} />
        <Route path="patients/:patientId" element={<Guard allowed={CAN.seePatients}><PatientOverviewPage /></Guard>} />
        <Route path="reports/:reportId" element={<Guard allowed={CAN.seePatients}><ReportPage /></Guard>} />
        <Route path="upload" element={<Guard allowed={CAN.upload}><UploadPage /></Guard>} />
        <Route path="review" element={<Guard allowed={CAN.upload}><ReviewQueuePage /></Guard>} />
        <Route path="admin/:section" element={<Guard allowed={CAN.administer}><AdminSection /></Guard>} />
        <Route path="help" element={<HelpPage />} />
        <Route path="help/:guide" element={<HelpPage />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

export function App({ queryClient = makeQueryClient() }: { queryClient?: QueryClient }) {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <AnnouncerProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </AnnouncerProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}
