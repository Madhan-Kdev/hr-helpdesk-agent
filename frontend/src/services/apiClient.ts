const DEFAULT_API_BASE_URL = "http://127.0.0.1:8000";

export function resolveApiBaseUrl(envBaseUrl: string | undefined = import.meta.env.VITE_API_BASE_URL): string {
  if (envBaseUrl !== undefined) {
    return envBaseUrl.trim();
  }
  return DEFAULT_API_BASE_URL;
}

export const API_BASE_URL: string = resolveApiBaseUrl();

export function buildApiUrl(path: string, baseUrl: string = API_BASE_URL): string {
  const normalizedBase = baseUrl.replace(/\/+$/, "");
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;

  if (
    normalizedBase.endsWith("/api/v1") &&
    (normalizedPath === "/api/v1" || normalizedPath.startsWith("/api/v1/"))
  ) {
    return `${normalizedBase}${normalizedPath.slice("/api/v1".length)}`;
  }

  return `${normalizedBase}${normalizedPath}`;
}

export class ApiClientError extends Error {
  readonly statusCode: number | null;

  constructor(message: string, statusCode: number | null = null) {
    super(message);
    this.name = "ApiClientError";
    this.statusCode = statusCode;
  }
}

export async function fetchJson<T>(
  path: string,
  signal?: AbortSignal,
): Promise<{ statusCode: number; data: T }> {
  const url = buildApiUrl(path);
  const response = await fetch(url, {
    method: "GET",
    headers: {
      Accept: "application/json",
    },
    signal,
  });

  const text = await response.text();
  if (!text) {
    throw new ApiClientError("Empty response received from server.", response.status);
  }

  let parsed: T;
  try {
    parsed = JSON.parse(text) as T;
  } catch {
    throw new ApiClientError("Invalid JSON response received from server.", response.status);
  }

  return {
    statusCode: response.status,
    data: parsed,
  };
}

export async function postJson<T>(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<{ statusCode: number; data: T }> {
  const url = buildApiUrl(path);
  const response = await fetch(url, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
    signal,
  });

  const text = await response.text();
  if (!text) {
    throw new ApiClientError("Empty response received from server.", response.status);
  }

  let parsed: T;
  try {
    parsed = JSON.parse(text) as T;
  } catch {
    throw new ApiClientError("Invalid JSON response received from server.", response.status);
  }

  return {
    statusCode: response.status,
    data: parsed,
  };
}

export async function postFormData<T>(
  path: string,
  formData: FormData,
  signal?: AbortSignal,
): Promise<{ statusCode: number; data: T }> {
  const url = buildApiUrl(path);
  const response = await fetch(url, {
    method: "POST",
    headers: {
      Accept: "application/json",
    },
    body: formData,
    signal,
  });

  const text = await response.text();
  if (!text) {
    throw new ApiClientError("Empty response received from server.", response.status);
  }

  let parsed: T;
  try {
    parsed = JSON.parse(text) as T;
  } catch {
    throw new ApiClientError("Invalid JSON response received from server.", response.status);
  }

  return {
    statusCode: response.status,
    data: parsed,
  };
}
