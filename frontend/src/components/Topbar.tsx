import { useEffect, useState } from "react";
import { Bell, Clock, Menu, RefreshCw, Wifi, WifiOff } from "lucide-react";

import type { FleetWebSocketConnectionState } from "../types/websocket";
import { formatRelativeTime, formatTimestampShort } from "../utils/formatters";
import { StatusBadge, type BadgeTone } from "./StatusBadge";

interface TopbarProps {
  currentSection: string;
  onOpenMobileMenu: () => void;
  alertCount: number;
  isDemoMode: boolean;
  backendConnected: boolean;
  wsState: FleetWebSocketConnectionState;
  lastWsEventAt: string | null;
  wsError: string | null;
  onReconnectWs: () => void;
}

function getWsDisplay(state: FleetWebSocketConnectionState): {
  label: string;
  tone: BadgeTone;
  description: string;
} {
  switch (state) {
    case "CONNECTED":
      return {
        label: "LIVE",
        tone: "success",
        description: "WebSocket /ws/fleet connected and streaming updates"
      };
    case "CONNECTING":
    case "RECONNECTING":
      return {
        label: "RECONNECTING",
        tone: "warning",
        description: "WebSocket recovery in progress with backoff"
      };
    case "ERROR":
      return {
        label: "ERROR",
        tone: "danger",
        description: "WebSocket transport error — fallback polling active"
      };
    default:
      return {
        label: "OFFLINE",
        tone: "neutral",
        description: "WebSocket disconnected — fallback polling active"
      };
  }
}

export function Topbar({
  currentSection,
  onOpenMobileMenu,
  alertCount,
  isDemoMode,
  backendConnected,
  wsState,
  lastWsEventAt,
  wsError,
  onReconnectWs
}: TopbarProps) {
  const [now, setNow] = useState<Date>(() => new Date());

  useEffect(() => {
    const timer = window.setInterval(() => {
      setNow(new Date());
    }, 1000);
    return () => window.clearInterval(timer);
  }, []);

  const formattedClock = new Intl.DateTimeFormat("en-US", {
    weekday: "short",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false
  }).format(now);

  const wsDisplay = getWsDisplay(wsState);
  const wsTooltip = `${wsDisplay.description}${
    lastWsEventAt
      ? ` · Last event: ${formatTimestampShort(lastWsEventAt)} (${formatRelativeTime(
          lastWsEventAt
        )})`
      : ""
  }${wsError ? ` · ${wsError}` : ""} · API: ${
    backendConnected ? "Reachable" : isDemoMode ? "Demo Fallback" : "Unreachable"
  }`;

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-slate-800/80 bg-[#090F1C]/90 px-4 backdrop-blur-md sm:px-6">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="rounded-lg border border-slate-800 bg-slate-900/70 p-2 text-slate-300 transition hover:border-blue-500/40 hover:text-white lg:hidden"
        >
          <Menu className="h-4 w-4" />
        </button>

        <div className="flex items-center gap-2 text-sm">
          <span className="hidden text-slate-500 sm:inline">FleetOS</span>
          <span className="hidden text-slate-600 sm:inline">/</span>
          <span className="font-medium text-slate-100">{currentSection}</span>
        </div>
      </div>

      <div className="flex items-center gap-2.5 sm:gap-3.5">
        {/* Compact WebSocket + REST connection indicator */}
        <div
          title={wsTooltip}
          aria-label={wsTooltip}
          className="hidden items-center gap-2 rounded-lg border border-slate-800/90 bg-slate-900/60 px-2.5 py-1 md:flex"
        >
          {wsState === "CONNECTED" ? (
            <Wifi className="h-3.5 w-3.5 text-emerald-400" />
          ) : (
            <WifiOff className="h-3.5 w-3.5 text-amber-400" />
          )}
          <span className="font-mono text-[10px] uppercase text-slate-400">
            WS
          </span>
          <StatusBadge
            label={wsDisplay.label}
            tone={wsDisplay.tone}
            showDot={wsState === "CONNECTED"}
            mono
          />
          {lastWsEventAt && (
            <span className="hidden font-mono text-[10px] text-slate-400 xl:inline tabular-nums">
              {formatRelativeTime(lastWsEventAt)}
            </span>
          )}
          {wsState !== "CONNECTED" && wsState !== "CONNECTING" && (
            <button
              type="button"
              onClick={onReconnectWs}
              title="Reconnect WebSocket"
              aria-label="Reconnect WebSocket"
              className="rounded p-0.5 text-slate-400 transition hover:text-cyan-300"
            >
              <RefreshCw className="h-3 w-3" />
            </button>
          )}
        </div>

        {/* Distinct API reachability status */}
        <div className="hidden items-center md:flex">
          {backendConnected ? (
            <StatusBadge label="API OK" tone="info" showDot={false} mono />
          ) : isDemoMode ? (
            <StatusBadge label="DEMO MODE" tone="demo" showDot={false} mono />
          ) : (
            <StatusBadge label="API OFFLINE" tone="danger" showDot={false} mono />
          )}
        </div>

        <div className="hidden items-center gap-1.5 rounded-lg border border-slate-800/90 bg-slate-900/60 px-2.5 py-1.5 font-mono text-xs text-slate-300 tabular-nums sm:flex">
          <Clock className="h-3.5 w-3.5 text-slate-400" />
          <span>{formattedClock}</span>
        </div>

        <button
          type="button"
          aria-label={`Notifications (${alertCount})`}
          title={
            isDemoMode
              ? `${alertCount} DEMO alert notifications`
              : `${alertCount} unacknowledged alerts`
          }
          className="relative flex h-9 w-9 items-center justify-center rounded-lg border border-slate-800 bg-slate-900/70 text-slate-300 transition hover:border-blue-500/40 hover:text-white"
        >
          <Bell className="h-4 w-4" />
          {alertCount > 0 && (
            <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-rose-500 px-1 font-mono text-[10px] font-semibold text-white tabular-nums">
              {alertCount > 99 ? "99+" : alertCount}
            </span>
          )}
        </button>
      </div>
    </header>
  );
}
