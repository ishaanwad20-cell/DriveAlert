import type { ReactNode } from "react";

import { StatusBadge } from "./StatusBadge";

interface PageHeaderProps {
  title: string;
  description: string;
  sourceLabel?: "LIVE API" | "DEMO DATA" | "MODULE SHELL";
  actions?: ReactNode;
}

export function PageHeader({
  title,
  description,
  sourceLabel,
  actions
}: PageHeaderProps) {
  const tone =
    sourceLabel === "LIVE API"
      ? "success"
      : sourceLabel === "DEMO DATA"
        ? "demo"
        : "neutral";

  return (
    <div className="mb-6 flex flex-col gap-4 border-b border-slate-800/80 pb-5 sm:flex-row sm:items-center sm:justify-between">
      <div className="space-y-1.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-xl font-semibold tracking-tight text-slate-100 sm:text-2xl">
            {title}
          </h1>
          {sourceLabel && (
            <StatusBadge label={sourceLabel} tone={tone} mono />
          )}
        </div>
        <p className="max-w-3xl text-sm text-slate-400">{description}</p>
      </div>

      {actions && (
        <div className="flex shrink-0 flex-wrap items-center gap-2.5">
          {actions}
        </div>
      )}
    </div>
  );
}
