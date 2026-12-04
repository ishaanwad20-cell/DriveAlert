import { BarChart3 } from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from "recharts";

import { EmptyState, ErrorState, LoadingState } from "../StateViews";
import { StatusBadge } from "../StatusBadge";
import type { ActivityChartSeries } from "../../utils/overviewAggregation";

interface FleetActivityChartProps {
  chartSeries: ActivityChartSeries;
  loading: boolean;
  error: string | null;
  isDemo: boolean;
  onRetry: () => void;
}

export function FleetActivityChart({
  chartSeries,
  loading,
  error,
  isDemo,
  onRetry
}: FleetActivityChartProps) {
  return (
    <section className="panel-surface rounded-xl p-5">
      <div className="mb-4 flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <BarChart3 className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Monitoring Event Activity
            </h2>
            {isDemo && (
              <StatusBadge label="DEMO" tone="demo" showDot={false} mono />
            )}
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            Observed span:{" "}
            <span className="font-mono text-slate-300">
              {chartSeries.rangeLabel}
            </span>
            {chartSeries.buckets.length > 0 && (
              <span>
                {" "}
                · {chartSeries.sampledCount} event(s)
                {chartSeries.isPartialSample
                  ? ` (latest ${chartSeries.sampledCount} of ${chartSeries.totalAvailableOnServer} stored)`
                  : ""}
              </span>
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-400">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-blue-500" />
            Normal (INFO)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-amber-400" />
            Warning
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-rose-500" />
            High Priority / System
          </span>
        </div>
      </div>

      {loading ? (
        <LoadingState rows={4} label="Aggregating monitoring timestamps..." />
      ) : error && !isDemo ? (
        <ErrorState
          title="Monitoring Activity Unavailable"
          message={error}
          onRetry={onRetry}
        />
      ) : chartSeries.buckets.length === 0 ? (
        <EmptyState
          title="No Monitoring Events Recorded"
          description="No monitoring events exist in the backend yet. Start a monitoring session or run the simulator to inspect time-bucketed event activity."
          actionLabel="Refresh"
          onAction={onRetry}
        />
      ) : (
        <div className="h-64 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart
              data={chartSeries.buckets}
              margin={{ top: 8, right: 12, left: -18, bottom: 0 }}
            >
              <defs>
                <linearGradient id="ovNormalGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#3B82F6" stopOpacity={0.28} />
                  <stop offset="95%" stopColor="#3B82F6" stopOpacity={0} />
                </linearGradient>
                <linearGradient id="ovWarnGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#F59E0B" stopOpacity={0.28} />
                  <stop offset="95%" stopColor="#F59E0B" stopOpacity={0} />
                </linearGradient>
                <linearGradient id="ovHighGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#F43F5E" stopOpacity={0.32} />
                  <stop offset="95%" stopColor="#F43F5E" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid
                stroke="rgba(148, 163, 184, 0.1)"
                strokeDasharray="3 3"
                vertical={false}
              />
              <XAxis
                dataKey="label"
                stroke="#64748B"
                fontSize={11}
                tickLine={false}
                axisLine={false}
              />
              <YAxis
                allowDecimals={false}
                stroke="#64748B"
                fontSize={11}
                tickLine={false}
                axisLine={false}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0D1424",
                  borderColor: "rgba(148, 163, 184, 0.25)",
                  borderRadius: "0.5rem",
                  fontSize: "12px",
                  color: "#F1F5F9"
                }}
              />
              <Area
                type="monotone"
                dataKey="normalEvents"
                name="Normal (INFO)"
                stroke="#3B82F6"
                strokeWidth={2}
                fill="url(#ovNormalGrad)"
              />
              <Area
                type="monotone"
                dataKey="warningEvents"
                name="Warning"
                stroke="#F59E0B"
                strokeWidth={2}
                fill="url(#ovWarnGrad)"
              />
              <Area
                type="monotone"
                dataKey="highPriorityOrSystemEvents"
                name="High Priority / System"
                stroke="#F43F5E"
                strokeWidth={2}
                fill="url(#ovHighGrad)"
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}
