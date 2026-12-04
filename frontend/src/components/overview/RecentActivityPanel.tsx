import { Activity } from "lucide-react";

import { EmptyState, ErrorState, LoadingState } from "../StateViews";
import { StatusBadge } from "../StatusBadge";
import { formatRelativeTime, formatTimestampShort } from "../../utils/formatters";
import type { ActivityFeedItem } from "../../utils/overviewAggregation";

interface RecentActivityPanelProps {
  items: ActivityFeedItem[];
  loading: boolean;
  error: string | null;
  isDemo: boolean;
  onRetry: () => void;
}

export function RecentActivityPanel({
  items,
  loading,
  error,
  isDemo,
  onRetry
}: RecentActivityPanelProps) {
  return (
    <section className="panel-surface rounded-xl p-5">
      <div className="mb-4 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Activity className="h-4 w-4 text-cyan-400" />
          <h2 className="text-sm font-semibold text-slate-100">
            Recent Fleet Activity Feed
          </h2>
        </div>
        {isDemo && (
          <StatusBadge label="DEMO" tone="demo" showDot={false} mono />
        )}
      </div>

      {loading ? (
        <LoadingState rows={4} label="Loading chronological fleet events..." />
      ) : error && !isDemo ? (
        <ErrorState
          title="Recent Activity Unavailable"
          message={error}
          onRetry={onRetry}
        />
      ) : items.length === 0 ? (
        <EmptyState
          title="No Recorded Fleet Activity"
          description="Events, session lifecycle milestones, and alert state transitions will appear here chronologically once data arrives."
        />
      ) : (
        <div className="divide-y divide-slate-800/70 rounded-lg border border-slate-800/80 bg-slate-900/40">
          {items.map((item) => (
            <div key={item.id} className="px-3.5 py-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge label={item.severity} mono />
                  <span className="text-xs font-medium text-slate-100">
                    {item.title}
                  </span>
                </div>
                <span className="font-mono text-[11px] text-slate-400 tabular-nums">
                  {formatTimestampShort(item.timestamp)} ·{" "}
                  {formatRelativeTime(item.timestamp)}
                </span>
              </div>

              <p className="mt-1.5 text-xs text-slate-300">{item.description}</p>

              {(item.driverLabel || item.deviceLabel) && (
                <p className="mt-1 font-mono text-[11px] text-slate-500">
                  {item.driverLabel ? `Driver: ${item.driverLabel}` : ""}
                  {item.driverLabel && item.deviceLabel ? " · " : ""}
                  {item.deviceLabel ? `Device: ${item.deviceLabel}` : ""}
                </p>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
