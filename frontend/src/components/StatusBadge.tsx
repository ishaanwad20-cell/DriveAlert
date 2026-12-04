import { formatLabelToken } from "../utils/formatters";

export type BadgeTone =
  | "neutral"
  | "info"
  | "success"
  | "warning"
  | "danger"
  | "demo";

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: "border-slate-600/40 bg-slate-800/70 text-slate-300",
  info: "border-blue-500/30 bg-blue-500/10 text-blue-300",
  success: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  warning: "border-amber-500/35 bg-amber-500/10 text-amber-300",
  danger: "border-rose-500/35 bg-rose-500/10 text-rose-300",
  demo: "border-cyan-500/35 bg-cyan-500/10 text-cyan-300"
};

const DOT_CLASSES: Record<BadgeTone, string> = {
  neutral: "bg-slate-400",
  info: "bg-blue-400",
  success: "bg-emerald-400",
  warning: "bg-amber-400",
  danger: "bg-rose-400",
  demo: "bg-cyan-400"
};

export function resolveStatusTone(value: string | null | undefined): BadgeTone {
  switch ((value || "").toUpperCase()) {
    case "CONNECTED":
    case "DRIVING":
    case "NORMAL_MONITORING":
    case "RESOLVED":
    case "OK":
      return "success";
    case "ON_DUTY":
    case "ACTIVE":
    case "INFO":
    case "ACKNOWLEDGED":
      return "info";
    case "BREAK":
    case "RECONNECTING":
    case "LIMITED_MONITORING":
    case "INSUFFICIENT_DATA":
    case "WARNING":
      return "warning";
    case "ERROR":
    case "FATIGUE_SUSPECTED":
    case "HIGH_PRIORITY_REVIEW":
    case "HIGH_PRIORITY":
    case "SENSOR_UNAVAILABLE":
    case "UNACKNOWLEDGED":
      return "danger";
    case "SIMULATED":
    case "DEMO":
      return "demo";
    default:
      return "neutral";
  }
}

interface StatusBadgeProps {
  label: string;
  tone?: BadgeTone;
  showDot?: boolean;
  mono?: boolean;
}

export function StatusBadge({
  label,
  tone,
  showDot = true,
  mono = false
}: StatusBadgeProps) {
  const resolvedTone = tone ?? resolveStatusTone(label);
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium tracking-wide ${TONE_CLASSES[resolvedTone]} ${
        mono ? "font-mono text-[11px]" : ""
      }`}
    >
      {showDot && (
        <span
          className={`h-1.5 w-1.5 rounded-full ${DOT_CLASSES[resolvedTone]}`}
          aria-hidden="true"
        />
      )}
      <span>{formatLabelToken(label)}</span>
    </span>
  );
}
