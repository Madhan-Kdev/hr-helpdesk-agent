import { fetchJson } from "./apiClient";
import type { ApiHealthResponse, DatabaseHealthResponse } from "../types/health";

export async function getApiHealth(signal?: AbortSignal): Promise<ApiHealthResponse> {
  const { statusCode, data } = await fetchJson<ApiHealthResponse>("/api/v1/health/", signal);
  if (statusCode < 200 || statusCode >= 300) {
    throw new Error(`Health endpoint returned HTTP ${statusCode}`);
  }
  return data;
}

export async function getDatabaseHealth(
  signal?: AbortSignal,
): Promise<DatabaseHealthResponse> {
  const { data } = await fetchJson<DatabaseHealthResponse>(
    "/api/v1/health/database",
    signal,
  );
  return data;
}
