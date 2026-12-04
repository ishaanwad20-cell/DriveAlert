import { useCallback, useEffect, useState } from "react";

import { useFleetRealtimeContext } from "../context/FleetRealtimeContext";
import { normalizeApiError } from "../services/apiClient";
import {
  completeDispatchRequest,
  confirmDispatchAssignment,
  createDispatchRequest,
  getDispatchAnalytics,
  getDispatchPolicy,
  getDispatchRecommendations,
  listDispatchHistory,
  listDispatchRequests,
  listDriverAvailability
} from "../services/dispatchService";
import type {
  DispatchAnalyticsSummary,
  DispatchAssignmentResponse,
  DispatchConfirmPayload,
  DispatchPolicyResponse,
  DispatchRecommendationResponse,
  DispatchRequestCreatePayload,
  DispatchRequestResponse,
  DriverAvailabilityResponse
} from "../types/api";
import {
  upsertDispatchAssignmentBounded,
  upsertDispatchRequestIfNewer
} from "../utils/realtimeReducers";

export function useSmartDispatch() {
  const realtime = useFleetRealtimeContext();
  const [policy, setPolicy] = useState<DispatchPolicyResponse | null>(null);
  const [requests, setRequests] = useState<DispatchRequestResponse[]>([]);
  const [availability, setAvailability] = useState<DriverAvailabilityResponse[]>([]);
  const [history, setHistory] = useState<DispatchAssignmentResponse[]>([]);
  const [analytics, setAnalytics] = useState<DispatchAnalyticsSummary | null>(null);
  const [selectedRequestId, setSelectedRequestId] = useState<string | null>(null);
  const [recommendations, setRecommendations] =
    useState<DispatchRecommendationResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [recsLoading, setRecsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const loadRecommendations = useCallback(
    async (requestId: string, broadcast = false) => {
      setRecsLoading(true);
      setSelectedRequestId(requestId);
      try {
        const res = await getDispatchRecommendations(requestId, broadcast);
        setRecommendations(res);
      } catch (err) {
        setActionError(normalizeApiError(err).message);
      } finally {
        setRecsLoading(false);
      }
    },
    []
  );

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [pol, reqRes, availRes, histRes, statsRes] = await Promise.all([
        getDispatchPolicy(),
        listDispatchRequests({ limit: 100, offset: 0 }),
        listDriverAvailability(false),
        listDispatchHistory({ limit: 50, offset: 0 }),
        getDispatchAnalytics()
      ]);
      setPolicy(pol);
      setRequests(reqRes.items);
      setAvailability(availRes);
      setHistory(histRes.items);
      setAnalytics(statsRes);
      setError(null);

      const firstOpen =
        reqRes.items.find((r) => r.status === "OPEN") ?? reqRes.items[0] ?? null;
      if (firstOpen && !selectedRequestId) {
        void loadRecommendations(firstOpen.request_id, false);
      }
    } catch (err) {
      setError(normalizeApiError(err).message);
    } finally {
      setLoading(false);
    }
  }, [loadRecommendations, selectedRequestId]);

  const refreshOperationalMeta = useCallback(async () => {
    try {
      const [availRes, statsRes] = await Promise.all([
        listDriverAvailability(false),
        getDispatchAnalytics()
      ]);
      setAvailability(availRes);
      setAnalytics(statsRes);
    } catch {
      // Preserve last loaded metadata cleanly
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    return realtime.subscribeMessages((msg) => {
      switch (msg.event_type) {
        case "dispatch_request_created":
          setRequests((prev) => upsertDispatchRequestIfNewer(prev, msg.data).items);
          void refreshOperationalMeta();
          break;
        case "dispatch_assignment_confirmed":
        case "dispatch_assignment_overridden":
          setHistory(
            (prev) => upsertDispatchAssignmentBounded(prev, msg.data).items
          );
          setRequests((prev) =>
            prev.map((r) =>
              r.request_id === msg.data.request_id
                ? {
                    ...r,
                    status: "ASSIGNED",
                    assigned_driver_id: msg.data.driver_id,
                    assigned_at: msg.data.decided_at
                  }
                : r
            )
          );
          void refreshOperationalMeta();
          break;
        case "fatigue_alert_created":
        case "alert_resolved":
        case "driver_status_updated":
          void refreshOperationalMeta();
          break;
      }
    });
  }, [realtime, refreshOperationalMeta]);

  const handleCreateRequest = useCallback(
    async (payload: DispatchRequestCreatePayload) => {
      setActionError(null);
      try {
        const created = await createDispatchRequest(payload);
        setRequests((prev) => upsertDispatchRequestIfNewer(prev, created).items);
        await refreshOperationalMeta();
        await loadRecommendations(created.request_id, true);
        return created;
      } catch (err) {
        const normalized = normalizeApiError(err);
        setActionError(normalized.message);
        throw normalized;
      }
    },
    [loadRecommendations, refreshOperationalMeta]
  );

  const handleConfirmAssignment = useCallback(
    async (requestId: string, payload: DispatchConfirmPayload) => {
      setActionError(null);
      try {
        const result = await confirmDispatchAssignment(requestId, payload);
        setHistory((prev) => upsertDispatchAssignmentBounded(prev, result).items);
        setRequests((prev) =>
          prev.map((r) =>
            r.request_id === requestId
              ? {
                  ...r,
                  status: "ASSIGNED",
                  assigned_driver_id: result.driver_id,
                  assigned_at: result.decided_at
                }
              : r
          )
        );
        await refreshOperationalMeta();
        await loadRecommendations(requestId, false);
        return result;
      } catch (err) {
        const normalized = normalizeApiError(err);
        setActionError(normalized.message);
        throw normalized;
      }
    },
    [loadRecommendations, refreshOperationalMeta]
  );

  const handleCompleteRequest = useCallback(
    async (requestId: string) => {
      setActionError(null);
      try {
        const updated = await completeDispatchRequest(requestId);
        setRequests((prev) => upsertDispatchRequestIfNewer(prev, updated).items);
        await refreshOperationalMeta();
        return updated;
      } catch (err) {
        const normalized = normalizeApiError(err);
        setActionError(normalized.message);
        throw normalized;
      }
    },
    [refreshOperationalMeta]
  );

  return {
    policy,
    requests,
    availability,
    history,
    analytics,
    selectedRequestId,
    recommendations,
    loading,
    recsLoading,
    error,
    actionError,
    setActionError,
    wsConnectionState: realtime.connectionState,
    refreshAll: loadAll,
    selectRequest: loadRecommendations,
    createRequest: handleCreateRequest,
    confirmAssignment: handleConfirmAssignment,
    completeRequest: handleCompleteRequest
  };
}
