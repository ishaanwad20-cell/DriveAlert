/**
 * Formatting helpers for timestamps, identifiers, and telemetry values.
 */

export function formatTimestampShort(isoString: string | null | undefined): string {
  if (!isoString) {
    return "—";
  }
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) {
    return "Invalid timestamp";
  }
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false
  }).format(date);
}

export function formatRelativeTime(isoString: string | null | undefined): string {
  if (!isoString) {
    return "Never";
  }
  const ts = new Date(isoString).getTime();
  if (Number.isNaN(ts)) {
    return "Unknown";
  }
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (diffSec < 60) {
    return `${diffSec}s ago`;
  }
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) {
    return `${diffMin}m ago`;
  }
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) {
    return `${diffHr}h ago`;
  }
  return `${Math.floor(diffHr / 24)}d ago`;
}

export function formatLabelToken(raw: string | null | undefined): string {
  if (!raw) {
    return "UNKNOWN";
  }
  return raw.replace(/_/g, " ");
}
