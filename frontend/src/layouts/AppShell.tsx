import { useCallback, useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Outlet, useLocation } from "react-router-dom";

import { FLEET_NAV_ITEMS, Sidebar } from "../components/Sidebar";
import { Topbar } from "../components/Topbar";
import { DEMO_FALLBACK_ENABLED } from "../config/env";
import { useFleetRealtime } from "../hooks/useFleetRealtime";
import { listAlerts } from "../services/alertsService";
import { BackendApiError } from "../services/apiClient";
import { DEMO_ALERTS } from "../services/demoData";
import { fetchBackendHealth } from "../services/monitoringService";

export function AppShell() {
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState<boolean>(false);
  const [backendConnected, setBackendConnected] = useState<boolean>(false);
  const [isDemoMode, setIsDemoMode] = useState<boolean>(false);
  const [alertCount, setAlertCount] = useState<number>(0);

  const realtime = useFleetRealtime();
  const location = useLocation();
  const activeNav =
    FLEET_NAV_ITEMS.find((item) => location.pathname.startsWith(item.path)) ??
    FLEET_NAV_ITEMS[0];

  const refreshTopbarCounts = useCallback(async () => {
    try {
      await fetchBackendHealth();
      const alerts = await listAlerts({
        acknowledgement_status: "UNACKNOWLEDGED",
        limit: 1
      });
      setBackendConnected(true);
      setIsDemoMode(false);
      setAlertCount(alerts.total);
    } catch (err) {
      const apiErr = err as BackendApiError;
      setBackendConnected(false);
      if (apiErr.isNetworkError && DEMO_FALLBACK_ENABLED) {
        setIsDemoMode(true);
        setAlertCount(
          DEMO_ALERTS.filter(
            (a) => a.acknowledgement_status === "UNACKNOWLEDGED"
          ).length
        );
      } else {
        setIsDemoMode(false);
        setAlertCount(0);
      }
    }
  }, []);

  useEffect(() => {
    void refreshTopbarCounts();
  }, [refreshTopbarCounts, location.pathname, realtime.reconnectSeq]);

  // Keep unacknowledged alert badge updated live via WebSocket without extra polling
  useEffect(() => {
    return realtime.subscribeMessages((msg) => {
      if (
        msg.event_type === "fatigue_alert_created" ||
        msg.event_type === "alert_acknowledged" ||
        msg.event_type === "alert_resolved"
      ) {
        void listAlerts({
          acknowledgement_status: "UNACKNOWLEDGED",
          limit: 1
        })
          .then((res) => {
            setAlertCount(res.total);
            setBackendConnected(true);
            setIsDemoMode(false);
          })
          .catch(() => {
            // Preserve last known state cleanly
          });
      }
    });
  }, [realtime]);

  return (
    <div className="flex min-h-screen bg-[#070B14] text-slate-100">
      <Sidebar
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar
          currentSection={activeNav.label}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
          alertCount={alertCount}
          isDemoMode={isDemoMode}
          backendConnected={backendConnected}
          wsState={realtime.connectionState}
          lastWsEventAt={realtime.lastTelemetryAt ?? realtime.lastMessageAt}
          wsError={realtime.lastError}
          onReconnectWs={realtime.reconnectNow}
        />

        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-[1440px]">
            <AnimatePresence mode="wait">
              <motion.div
                key={location.pathname}
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -4 }}
                transition={{ duration: 0.14, ease: "easeOut" }}
              >
                <Outlet />
              </motion.div>
            </AnimatePresence>
          </div>
        </main>
      </div>
    </div>
  );
}
