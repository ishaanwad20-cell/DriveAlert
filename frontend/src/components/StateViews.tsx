import {
  AlertTriangle,
  Database,
  Info,
  RefreshCw
} from "lucide-react";

interface LoadingStateProps {
  rows?: number;
  label?: string;
}

export function LoadingState({
  rows = 5,
  label = "Loading telemetry records..."
}: LoadingStateProps) {
  return (
    <div className="panel-surface rounded-xl p-6">
      <div className="mb-4 flex items-center gap-2.5 text-xs font-medium uppercase tracking-wider text-slate-400">
        <RefreshCw className="h-3.5 w-3.5 animate-spin text-blue-400" />
        <span>{label}</span>
      </div>
      <div className="space-y-3">
        {Array.from({ length: rows }).map((_, idx) => (
          <div
            key={idx}
            className="h-10 w-full animate-pulse rounded-lg bg-slate-800/60"
          />
        ))}
      </div>
    </div>
  );
}

interface EmptyStateProps {
  title: string;
  description: string;
  actionLabel?: string;
  onAction?: () => void;
}

export function EmptyState({
  title,
  description,
  actionLabel,
  onAction
}: EmptyStateProps) {
  return (
    <div className="panel-surface flex flex-col items-center justify-center rounded-xl px-6 py-12 text-center">
      <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-lg border border-slate-700/60 bg-slate-800/70 text-slate-400">
        <Database className="h-5 w-5" />
      </div>
      <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
      <p className="mt-1 max-w-md text-xs leading-relaxed text-slate-400">
        {description}
      </p>
      {actionLabel && onAction && (
        <button
          type="button"
          onClick={onAction}
          className="mt-4 inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-blue-500/50 hover:text-white"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          <span>{actionLabel}</span>
        </button>
      )}
    </div>
  );
}

interface ErrorStateProps {
  title?: string;
  message: string;
  onRetry?: () => void;
}

export function ErrorState({
  title = "Backend Request Failed",
  message,
  onRetry
}: ErrorStateProps) {
  return (
    <div className="rounded-xl border border-rose-500/30 bg-rose-950/20 p-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3">
          <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-rose-500/30 bg-rose-500/15 text-rose-300">
            <AlertTriangle className="h-4 w-4" />
          </div>
          <div>
            <h3 className="text-sm font-semibold text-rose-200">{title}</h3>
            <p className="mt-0.5 text-xs text-rose-300/80">{message}</p>
          </div>
        </div>

        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-xs font-medium text-rose-100 transition hover:bg-rose-500/25"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Retry</span>
          </button>
        )}
      </div>
    </div>
  );
}

interface DemoNoticeBannerProps {
  backendError?: string | null;
  onRetry?: () => void;
}

export function DemoNoticeBanner({
  backendError,
  onRetry
}: DemoNoticeBannerProps) {
  return (
    <div className="mb-5 flex flex-col gap-3 rounded-xl border border-cyan-500/30 bg-cyan-950/20 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-start gap-3">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />
        <div className="text-xs leading-relaxed text-cyan-100/90">
          <span className="font-semibold text-cyan-300">
            DEMO / SIMULATED MODE ACTIVE:
          </span>{" "}
          Backend unreachable{backendError ? ` (${backendError})` : ""}. Showing
          isolated demonstration records — these are{" "}
          <span className="underline decoration-cyan-500/50">not</span> physical
          sensor readings.
        </div>
      </div>

      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-cyan-500/35 bg-cyan-500/10 px-3 py-1.5 text-xs font-medium text-cyan-200 transition hover:bg-cyan-500/20"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          <span>Reconnect Live API</span>
        </button>
      )}
    </div>
  );
}
