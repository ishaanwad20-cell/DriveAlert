import type { LucideIcon } from "lucide-react";
import { ArrowUpRight } from "lucide-react";
import { Link } from "react-router-dom";

import { StatusBadge } from "./StatusBadge";

interface MetricCardProps {
  title: string;
  value: string | number;
  subtitle: string;
  secondaryMeta?: string;
  icon: LucideIcon;
  accent?: "blue" | "cyan" | "emerald" | "amber" | "rose";
  isDemo?: boolean;
  loading?: boolean;
  to?: string;
}

const ACCENT_ICON_STYLES = {
  blue: "border-blue-500/25 bg-blue-500/10 text-blue-400",
  cyan: "border-cyan-500/25 bg-cyan-500/10 text-cyan-400",
  emerald: "border-emerald-500/25 bg-emerald-500/10 text-emerald-400",
  amber: "border-amber-500/25 bg-amber-500/10 text-amber-400",
  rose: "border-rose-500/25 bg-rose-500/10 text-rose-400"
};

export function MetricCard({
  title,
  value,
  subtitle,
  secondaryMeta,
  icon: Icon,
  accent = "blue",
  isDemo = false,
  loading = false,
  to
}: MetricCardProps) {
  const cardBody = (
    <div
      className={`panel-surface rounded-xl p-5 transition-all duration-150 ${
        to
          ? "group cursor-pointer hover:-translate-y-0.5 hover:border-blue-500/40"
          : "hover:border-slate-500/30"
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
              {title}
            </p>
            {isDemo && (
              <StatusBadge label="DEMO" tone="demo" showDot={false} mono />
            )}
          </div>
          {loading ? (
            <div className="h-8 w-20 animate-pulse rounded bg-slate-800/80" />
          ) : (
            <p className="font-mono text-2xl font-semibold tracking-tight text-slate-100 tabular-nums">
              {value}
            </p>
          )}
        </div>

        <div
          className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border ${ACCENT_ICON_STYLES[accent]}`}
        >
          <Icon className="h-5 w-5" />
        </div>
      </div>

      <div className="mt-3 flex items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-xs text-slate-300">{subtitle}</p>
          {secondaryMeta && (
            <p className="mt-0.5 truncate font-mono text-[11px] text-slate-500">
              {secondaryMeta}
            </p>
          )}
        </div>

        {to && (
          <ArrowUpRight className="h-4 w-4 shrink-0 text-slate-500 transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-cyan-400" />
        )}
      </div>
    </div>
  );

  if (to) {
    return (
      <Link to={to} className="block focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 rounded-xl">
        {cardBody}
      </Link>
    );
  }

  return cardBody;
}
