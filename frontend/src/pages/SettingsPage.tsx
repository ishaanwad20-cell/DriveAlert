import { useState } from "react";
import { CheckCircle2, RefreshCw, Settings as SettingsIcon } from "lucide-react";

import { PageHeader } from "../components/PageHeader";
import { StatusBadge } from "../components/StatusBadge";
import {
  API_BASE_URL,
  DEMO_FALLBACK_ENABLED,
  WS_FLEET_URL
} from "../config/env";
import { BackendApiError } from "../services/apiClient";
import { fetchBackendHealth } from "../services/monitoringService";
import type { HealthResponse } from "../types/api";

export function SettingsPage() {
  const [testing, setTesting] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [probeError, setProbeError] = useState<string | null>(null);

  async function handleTestConnection() {
    setTesting(true);
    setProbeError(null);
    try {
      const result = await fetchBackendHealth();
      setHealth(result);
    } catch (err) {
      const apiErr = err as BackendApiError;
      setHealth(null);
      setProbeError(apiErr.message);
    } finally {
      setTesting(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="Platform Settings"
        description="Runtime API endpoint configuration, demo-mode behavior, and backend connectivity verification."
        sourceLabel="MODULE SHELL"
      />

      <div className="grid gap-5 lg:grid-cols-2">
        <section className="panel-surface rounded-xl p-6">
          <div className="flex items-center gap-2.5">
            <SettingsIcon className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Runtime Environment Configuration
            </h2>
          </div>

          <dl className="mt-5 space-y-4 text-xs">
            <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3.5">
              <dt className="font-medium uppercase tracking-wider text-slate-400">
                Backend API Base URL (VITE_API_BASE_URL)
              </dt>
              <dd className="mt-1 font-mono text-sm text-slate-100">
                {API_BASE_URL}
              </dd>
            </div>

            <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3.5">
              <dt className="font-medium uppercase tracking-wider text-slate-400">
                WebSocket Endpoint
              </dt>
              <dd className="mt-1 font-mono text-sm text-slate-100">
                {WS_FLEET_URL}
              </dd>
            </div>

            <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900/50 p-3.5">
              <div>
                <dt className="font-medium uppercase tracking-wider text-slate-400">
                  Demo Fallback Mode (VITE_ENABLE_DEMO_FALLBACK)
                </dt>
                <dd className="mt-1 text-slate-400">
                  Displays labeled DEMO / SIMULATED records only when the
                  backend cannot be reached.
                </dd>
              </div>
              <StatusBadge
                label={DEMO_FALLBACK_ENABLED ? "ENABLED" : "DISABLED"}
                tone={DEMO_FALLBACK_ENABLED ? "demo" : "neutral"}
                mono
              />
            </div>
          </dl>
        </section>

        <section className="panel-surface rounded-xl p-6">
          <h2 className="text-sm font-semibold text-slate-100">
            Backend Connectivity Check
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            Verify live HTTP reachability against Module 9{" "}
            <code className="font-mono text-slate-300">GET /api/health</code>.
          </p>

          <button
            type="button"
            onClick={() => void handleTestConnection()}
            disabled={testing}
            className="mt-4 inline-flex items-center gap-2 rounded-lg border border-blue-500/40 bg-blue-500/15 px-4 py-2 text-xs font-medium text-blue-200 transition hover:bg-blue-500/25 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${testing ? "animate-spin" : ""}`} />
            <span>{testing ? "Testing Connection..." : "Probe /api/health"}</span>
          </button>

          {health && (
            <div className="mt-4 rounded-lg border border-emerald-500/30 bg-emerald-950/20 p-4 text-xs">
              <div className="flex items-center gap-2 font-semibold text-emerald-300">
                <CheckCircle2 className="h-4 w-4" />
                <span>Backend Reachable ({health.status})</span>
              </div>
              <p className="mt-2 font-mono text-slate-300">
                DB: {health.database_status} · WS Clients:{" "}
                {health.websocket_clients}
              </p>
              <p className="mt-1 font-mono text-[11px] text-slate-400">
                Server UTC: {health.timestamp}
              </p>
            </div>
          )}

          {probeError && (
            <div className="mt-4 rounded-lg border border-rose-500/30 bg-rose-950/20 p-4 text-xs text-rose-200">
              {probeError}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
