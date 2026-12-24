import { useCallback, useEffect, useState } from "react";
import { getApiHealth, getDatabaseHealth } from "../services/healthService";
import type { ServiceHealthState, SystemHealthSnapshot } from "../types/health";

const INITIAL_SNAPSHOT: SystemHealthSnapshot = {
  state: "checking",
  api: null,
  database: null,
  errorMessage: null,
  lastCheckedAt: null,
};

export function useHealthStatus() {
  const [snapshot, setSnapshot] = useState<SystemHealthSnapshot>(INITIAL_SNAPSHOT);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    setSnapshot((prev) => ({
      ...prev,
      state: "checking",
      errorMessage: null,
    }));

    try {
      const api = await getApiHealth(signal);

      let database = null;
      let state: ServiceHealthState = "healthy";
      try {
        database = await getDatabaseHealth(signal);
        if (database.database !== "connected") {
          state = "degraded";
        }
      } catch {
        state = "degraded";
      }

      setSnapshot({
        state,
        api,
        database,
        errorMessage: null,
        lastCheckedAt: new Date(),
      });
    } catch (error) {
      if (signal?.aborted) {
        return;
      }
      const message =
        error instanceof Error
          ? error.message
          : "Unable to reach the backend health service.";
      setSnapshot({
        state: "offline",
        api: null,
        database: null,
        errorMessage: message,
        lastCheckedAt: new Date(),
      });
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    return () => controller.abort();
  }, [refresh]);

  return {
    snapshot,
    refresh: () => void refresh(),
  };
}
