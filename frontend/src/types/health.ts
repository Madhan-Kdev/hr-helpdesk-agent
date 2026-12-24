export type ServiceHealthState = "checking" | "healthy" | "degraded" | "offline";

export interface ApiHealthResponse {
  status: string;
  app_name: string;
  api_version: string;
}

export interface DatabaseHealthResponse {
  status: string;
  database: string;
  message: string;
}

export interface SystemHealthSnapshot {
  state: ServiceHealthState;
  api: ApiHealthResponse | null;
  database: DatabaseHealthResponse | null;
  errorMessage: string | null;
  lastCheckedAt: Date | null;
}
