/**
 * Centralized frontend runtime configuration.
 *
 * Defaults match Module 9 FastAPI server (`http://127.0.0.1:8000`) and allow
 * overriding cleanly via `VITE_API_BASE_URL` and `VITE_ENABLE_DEMO_FALLBACK`.
 */

const metaEnv = import.meta.env as Partial<ImportMetaEnv> | undefined;

const rawBaseUrl =
  metaEnv?.VITE_API_BASE_URL?.trim() || "http://127.0.0.1:8000";

export const API_BASE_URL = rawBaseUrl.replace(/\/+$/, "");

export const WS_FLEET_URL = `${API_BASE_URL.replace(/^http/, "ws")}/ws/fleet`;

export const DEMO_FALLBACK_ENABLED =
  (metaEnv?.VITE_ENABLE_DEMO_FALLBACK ?? "true").toLowerCase() !==
  "false";

const rawBridgeUrl =
  metaEnv?.VITE_LOCAL_BRIDGE_WS_URL?.trim() || "ws://127.0.0.1:8765/ws/camera";

export function isLoopbackWebSocketUrl(urlStr: string): boolean {
  try {
    const parsed = new URL(urlStr);
    const isWs = parsed.protocol === "ws:" || parsed.protocol === "wss:";
    const host = parsed.hostname.toLowerCase();
    return (
      isWs &&
      (host === "127.0.0.1" || host === "localhost" || host === "::1" || host === "[::1]")
    );
  } catch {
    return false;
  }
}

export const LOCAL_BRIDGE_WS_URL = isLoopbackWebSocketUrl(rawBridgeUrl)
  ? rawBridgeUrl
  : "ws://127.0.0.1:8765/ws/camera";

export const API_TIMEOUT_MS = 6000;
