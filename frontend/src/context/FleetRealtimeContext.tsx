import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode
} from "react";

import {
  sharedFleetWebSocket,
  type FleetWebSocketClient
} from "../services/fleetWebSocket";
import type {
  FleetWebSocketConnectionState,
  ParsedFleetWebSocketMessage
} from "../types/websocket";

export interface FleetRealtimeContextValue {
  connectionState: FleetWebSocketConnectionState;
  lastMessageAt: string | null;
  lastTelemetryAt: string | null;
  reconnectSeq: number;
  reconnectAttempt: number;
  lastError: string | null;
  subscribeMessages: (
    listener: (message: ParsedFleetWebSocketMessage) => void
  ) => () => void;
  reconnectNow: () => void;
}

const FleetRealtimeContext = createContext<FleetRealtimeContextValue | null>(
  null
);

interface FleetRealtimeProviderProps {
  children: ReactNode;
  client?: FleetWebSocketClient;
  autoConnect?: boolean;
}

export function FleetRealtimeProvider({
  children,
  client = sharedFleetWebSocket,
  autoConnect = true
}: FleetRealtimeProviderProps) {
  const [connectionState, setConnectionState] =
    useState<FleetWebSocketConnectionState>(() => client.getState());
  const [lastMessageAt, setLastMessageAt] = useState<string | null>(null);
  const [lastTelemetryAt, setLastTelemetryAt] = useState<string | null>(null);
  const [reconnectSeq, setReconnectSeq] = useState<number>(0);
  const [reconnectAttempt, setReconnectAttempt] = useState<number>(0);
  const [lastError, setLastError] = useState<string | null>(null);

  const hasConnectedOnceRef = useRef<boolean>(false);
  const prevStateRef = useRef<FleetWebSocketConnectionState>(client.getState());

  useEffect(() => {
    const unsubState = client.subscribeState((nextState) => {
      const prevState = prevStateRef.current;
      prevStateRef.current = nextState;
      setConnectionState(nextState);
      setReconnectAttempt(client.getReconnectAttempt());

      if (nextState === "CONNECTED") {
        setLastError(null);
        if (hasConnectedOnceRef.current && prevState !== "CONNECTED") {
          setReconnectSeq((seq) => seq + 1);
        }
        hasConnectedOnceRef.current = true;
      }
    });

    const unsubMessages = client.subscribeMessages((msg) => {
      setLastMessageAt(msg.timestamp);
      if (msg.event_type !== "heartbeat" && msg.event_type !== "pong") {
        setLastTelemetryAt(msg.timestamp);
      }
    });

    const unsubErrors = client.subscribeErrors((reason) => {
      setLastError(reason);
    });

    if (autoConnect) {
      client.connect();
    }

    return () => {
      unsubState();
      unsubMessages();
      unsubErrors();
      if (autoConnect) {
        client.disconnect();
      }
    };
  }, [client, autoConnect]);

  const subscribeMessages = useCallback(
    (listener: (message: ParsedFleetWebSocketMessage) => void) =>
      client.subscribeMessages(listener),
    [client]
  );

  const reconnectNow = useCallback(() => {
    client.disconnect();
    client.connect();
  }, [client]);

  const value = useMemo<FleetRealtimeContextValue>(
    () => ({
      connectionState,
      lastMessageAt,
      lastTelemetryAt,
      reconnectSeq,
      reconnectAttempt,
      lastError,
      subscribeMessages,
      reconnectNow
    }),
    [
      connectionState,
      lastMessageAt,
      lastTelemetryAt,
      reconnectSeq,
      reconnectAttempt,
      lastError,
      subscribeMessages,
      reconnectNow
    ]
  );

  return (
    <FleetRealtimeContext.Provider value={value}>
      {children}
    </FleetRealtimeContext.Provider>
  );
}

export function useFleetRealtimeContext(): FleetRealtimeContextValue {
  const ctx = useContext(FleetRealtimeContext);
  if (!ctx) {
    throw new Error(
      "useFleetRealtimeContext must be used inside FleetRealtimeProvider"
    );
  }
  return ctx;
}
