import { BarChart3 } from "lucide-react";

import { PlaceholderModulePage } from "../components/PlaceholderModulePage";

export function AnalyticsPage() {
  return (
    <PlaceholderModulePage
      title="Fleet Analytics"
      description="Historical fatigue incident distributions, modality availability rates, and session trend reporting using Recharts visualizations."
      targetModule="Module 10.4"
      icon={BarChart3}
      plannedCapabilities={[
        "Time-range fatigue incident frequency charts",
        "Vision vs ECG_HRV modality uptime and lead-off breakdown",
        "Per-driver & per-device alert acknowledgement response times",
        "Exportable session telemetry summaries"
      ]}
      backendContractNotes={[
        "GET /api/monitoring/events?since=...&until=...",
        "GET /api/alerts",
        "GET /api/sessions"
      ]}
    />
  );
}
