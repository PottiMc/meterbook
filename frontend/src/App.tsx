import { Fragment, lazy, Suspense, useState, type ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserRouter, createRoutesFromElements, Navigate, Outlet, Route, useLocation, useParams } from "react-router";
import { RouterProvider } from "react-router/dom";
import { Layout } from "./components/Layout";
import { Loading } from "./components/ui";
import { useLang } from "./i18n";
import { ROUTER_BASENAME } from "./lib/base";
import { PropertyProvider } from "./lib/property";
import { Contracts } from "./pages/Contracts";
import { MeterDetail } from "./pages/meter/MeterDetail";
import { AnalysisRedirect } from "./pages/AnalysisRedirect";
import { More } from "./pages/More";
import { Overview } from "./pages/Overview";

// Pages used now and then load on demand; start page, analysis and contracts stay in the main bundle.
const ContractForm = lazy(() => import("./pages/ContractForm").then((m) => ({ default: m.ContractForm })));
const Import = lazy(() => import("./pages/Import").then((m) => ({ default: m.Import })));
const Review = lazy(() => import("./pages/Review").then((m) => ({ default: m.Review })));
const PropertyPage = lazy(() => import("./pages/PropertyPage").then((m) => ({ default: m.PropertyPage })));
const HouseholdPage = lazy(() => import("./pages/HouseholdPage").then((m) => ({ default: m.HouseholdPage })));
const ExceptionsPage = lazy(() => import("./pages/ExceptionsPage").then((m) => ({ default: m.ExceptionsPage })));
const Settings = lazy(() => import("./pages/Settings").then((m) => ({ default: m.Settings })));
const HomeAssistant = lazy(() => import("./pages/HomeAssistant").then((m) => ({ default: m.HomeAssistant })));
const BackupPage = lazy(() => import("./pages/BackupPage").then((m) => ({ default: m.BackupPage })));
const SetupWizard = lazy(() => import("./pages/setup/SetupWizard").then((m) => ({ default: m.SetupWizard })));

// Paths, sub-paths and #anchors of older versions (German names): bookmarks, links in Home Assistant.
// The same tables are kept in backend/src/meterbook/domain/legacy_values.py (ROUTES, HASH_ANCHORS).
const LEGACY_SUBPATH: Record<string, string> = { neu: "new", ablesungen: "readings", einstellungen: "settings", statistik: "" };
const LEGACY_HASH: Record<string, string> = {
  haushalt: "household",
  heizung: "heating",
  warmwasser: "hot_water",
  "e-mobilitaet": "ev",
  klima: "cooling",
  weitere: "other",
  wetter: "weather",
  zaehler: "meters",
  ausnahmen: "exceptions",
  temperatur: "temperature",
  waehrung: "currency",
  sprache: "language",
};

/** Redirect an old path to its new one (":id" and the rest of the path are carried over), keeping ?query and #anchor. */
function LegacyRedirect({ to }: { to: string }) {
  const { hash, search } = useLocation();
  const params = useParams();
  const rest = (params["*"] ?? "")
    .split("/")
    .map((s) => LEGACY_SUBPATH[s] ?? s)
    .filter(Boolean)
    .join("/");
  const anchor = hash.slice(1);
  const path = to.replace(":id", params.id ?? "") + (rest ? `/${rest}` : "");
  return <Navigate to={`${path}${search}${anchor ? `#${LEGACY_HASH[anchor] ?? anchor}` : ""}`} replace />;
}

const page = (el: ReactNode) => <Suspense fallback={<Loading />}>{el}</Suspense>;

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 30_000, refetchOnWindowFocus: false, retry: 1 },
  },
});

/** Keyed on the language: a switch re-renders every page with the new texts. */
function LangRoot() {
  const lang = useLang();
  return (
    <Fragment key={lang}>
      <Outlet />
    </Fragment>
  );
}

const routes = createRoutesFromElements(
  <Route element={<LangRoot />}>
    {/* the setup assistant has its own, distraction-free frame */}
    <Route path="setup" element={page(<SetupWizard />)} />
    <Route path="einrichtung" element={<LegacyRedirect to="/setup" />} />
    <Route element={<Layout />}>
      <Route index element={<Overview />} />
      <Route path="analysis" element={<AnalysisRedirect />} />
      <Route path="meters/:id/*" element={<MeterDetail />} />
      <Route path="contracts" element={<Contracts />} />
      <Route path="contracts/new" element={page(<ContractForm />)} />
      <Route path="contracts/:id" element={page(<ContractForm />)} />
      <Route path="import" element={page(<Import />)} />
      <Route path="property" element={page(<PropertyPage />)} />
      <Route path="property/new" element={page(<PropertyPage isNew />)} />
      <Route path="exceptions" element={page(<ExceptionsPage />)} />
      <Route path="household" element={page(<HouseholdPage />)} />
      <Route path="more" element={<More />} />
      <Route path="review" element={page(<Review />)} />
      <Route path="home-assistant" element={page(<HomeAssistant />)} />
      <Route path="settings" element={page(<Settings />)} />
      <Route path="backup" element={page(<BackupPage />)} />
      {/* old German paths */}
      <Route path="auswertung" element={<LegacyRedirect to="/analysis" />} />
      <Route path="zaehler/:id/*" element={<LegacyRedirect to="/meters/:id" />} />
      <Route path="vertraege/*" element={<LegacyRedirect to="/contracts" />} />
      <Route path="objekt/*" element={<LegacyRedirect to="/property" />} />
      <Route path="ausnahmen" element={<LegacyRedirect to="/exceptions" />} />
      <Route path="raeume" element={<LegacyRedirect to="/exceptions" />} />
      <Route path="haustechnik" element={<LegacyRedirect to="/household" />} />
      <Route path="haushalt-technik" element={<LegacyRedirect to="/household" />} />
      <Route path="wetter" element={<Navigate to="/household#weather" replace />} />
      <Route path="mehr" element={<LegacyRedirect to="/more" />} />
      <Route path="pruefliste" element={<LegacyRedirect to="/review" />} />
      <Route path="einstellungen" element={<LegacyRedirect to="/settings" />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Route>
  </Route>,
);

export function App() {
  // A data router (needed for useBlocker: unsaved-changes guard). The basename is the ingress
  // prefix read from <base href> at start-up (lib/base.ts), as with the former <BrowserRouter>.
  const [router] = useState(() => createBrowserRouter(routes, { basename: ROUTER_BASENAME }));
  return (
    <QueryClientProvider client={queryClient}>
      <PropertyProvider>
        <RouterProvider router={router} />
      </PropertyProvider>
    </QueryClientProvider>
  );
}
