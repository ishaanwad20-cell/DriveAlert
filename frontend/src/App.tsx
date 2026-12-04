import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { LoadingState } from "./components/StateViews";
import { FleetRealtimeProvider } from "./context/FleetRealtimeContext";
import { AppShell } from "./layouts/AppShell";

const OverviewPage = lazy(() =>
  import("./pages/OverviewPage").then((m) => ({ default: m.OverviewPage }))
);
const DriversPage = lazy(() =>
  import("./pages/DriversPage").then((m) => ({ default: m.DriversPage }))
);
const DevicesPage = lazy(() =>
  import("./pages/DevicesPage").then((m) => ({ default: m.DevicesPage }))
);
const LiveMonitoringPage = lazy(() =>
  import("./pages/LiveMonitoringPage").then((m) => ({
    default: m.LiveMonitoringPage
  }))
);
const FatigueEventsPage = lazy(() =>
  import("./pages/FatigueEventsPage").then((m) => ({
    default: m.FatigueEventsPage
  }))
);
const ShiftManagementPage = lazy(() =>
  import("./pages/ShiftManagementPage").then((m) => ({
    default: m.ShiftManagementPage
  }))
);
const SmartDispatchPage = lazy(() =>
  import("./pages/SmartDispatchPage").then((m) => ({
    default: m.SmartDispatchPage
  }))
);
const AnalyticsPage = lazy(() =>
  import("./pages/AnalyticsPage").then((m) => ({ default: m.AnalyticsPage }))
);
const SettingsPage = lazy(() =>
  import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);
const DriverConsolePage = lazy(() =>
  import("./pages/DriverConsolePage").then((m) => ({
    default: m.DriverConsolePage
  }))
);

function RouteLoadingFallback() {
  return <LoadingState rows={5} label="Loading dashboard module..." />;
}

export function App() {
  return (
    <FleetRealtimeProvider>
      <BrowserRouter>
        <Routes>
        <Route element={<AppShell />}>
          <Route index element={<Navigate to="/overview" replace />} />
          <Route
            path="/overview"
            element={
              <Suspense fallback={<RouteLoadingFallback />}>
                <OverviewPage />
              </Suspense>
            }
          />
          <Route
            path="/drivers"
            element={
              <Suspense fallback={<RouteLoadingFallback />}>
                <DriversPage />
              </Suspense>
            }
          />
          <Route
            path="/devices"
            element={
              <Suspense fallback={<RouteLoadingFallback />}>
                <DevicesPage />
              </Suspense>
            }
          />
          <Route
            path="/monitoring"
            element={
              <Suspense fallback={<RouteLoadingFallback />}>
                <LiveMonitoringPage />
              </Suspense>
            }
          />
          <Route
            path="/events"
            element={
              <Suspense fallback={<RouteLoadingFallback />}>
                <FatigueEventsPage />
              </Suspense>
            }
          />
          <Route
            path="/shifts"
            element={
              <Suspense fallback={<RouteLoadingFallback />}>
                <ShiftManagementPage />
              </Suspense>
            }
          />
          <Route
            path="/dispatch"
            element={
              <Suspense fallback={<RouteLoadingFallback />}>
                <SmartDispatchPage />
              </Suspense>
            }
          />
          <Route
            path="/analytics"
            element={
              <Suspense fallback={<RouteLoadingFallback />}>
                <AnalyticsPage />
              </Suspense>
            }
          />
          <Route
            path="/settings"
            element={
              <Suspense fallback={<RouteLoadingFallback />}>
                <SettingsPage />
              </Suspense>
            }
          />
          <Route
            path="/driver-console"
            element={
              <Suspense fallback={<RouteLoadingFallback />}>
                <DriverConsolePage />
              </Suspense>
            }
          />
            <Route path="*" element={<Navigate to="/overview" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </FleetRealtimeProvider>
  );
}

export default App;
