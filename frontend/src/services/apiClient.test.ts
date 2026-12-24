import { describe, expect, it } from "vitest";
import { buildApiUrl, resolveApiBaseUrl } from "./apiClient";

describe("apiClient URL configuration", () => {
  it("preserves local development default when VITE_API_BASE_URL is unset", () => {
    expect(resolveApiBaseUrl(undefined)).toBe("http://127.0.0.1:8000");
  });

  it("uses relative /api/v1 base URL when configured for Docker production", () => {
    expect(resolveApiBaseUrl("/api/v1")).toBe("/api/v1");
  });

  it("builds local development URLs without altering /api/v1 paths", () => {
    expect(buildApiUrl("/api/v1/chat/", "http://127.0.0.1:8000")).toBe(
      "http://127.0.0.1:8000/api/v1/chat/",
    );
    expect(buildApiUrl("/api/v1/health/db", "http://127.0.0.1:8000")).toBe(
      "http://127.0.0.1:8000/api/v1/health/db",
    );
  });

  it("avoids duplicating /api/v1 when base URL is /api/v1", () => {
    expect(buildApiUrl("/api/v1/chat/", "/api/v1")).toBe("/api/v1/chat/");
    expect(buildApiUrl("/api/v1/health/db", "/api/v1")).toBe("/api/v1/health/db");
    expect(buildApiUrl("/api/v1/voice/chat", "/api/v1/")).toBe("/api/v1/voice/chat");
  });
});
