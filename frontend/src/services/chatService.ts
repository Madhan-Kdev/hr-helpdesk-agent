import { fetchJson, postJson } from "./apiClient";
import type {
  ChatResponse,
  DocumentsListResponse,
  IngestResponse,
} from "../types/chat";

export async function askHelpdesk(
  question: string,
  signal?: AbortSignal,
): Promise<ChatResponse> {
  const { statusCode, data } = await postJson<ChatResponse>(
    "/api/v1/chat/",
    { question },
    signal,
  );
  if (statusCode === 400 && data?.mode === "validation_error") {
    return data;
  }
  if (statusCode < 200 || statusCode >= 300) {
    throw new Error(`Chat request failed with HTTP ${statusCode}`);
  }
  return data;
}

export async function getDocuments(
  signal?: AbortSignal,
): Promise<DocumentsListResponse> {
  const { statusCode, data } = await fetchJson<DocumentsListResponse>(
    "/api/v1/documents/",
    signal,
  );
  if (statusCode < 200 || statusCode >= 300) {
    throw new Error(`Documents endpoint returned HTTP ${statusCode}`);
  }
  return data;
}

export async function ingestDocuments(
  signal?: AbortSignal,
): Promise<IngestResponse> {
  const { statusCode, data } = await postJson<IngestResponse>(
    "/api/v1/documents/ingest",
    undefined,
    signal,
  );
  if (statusCode < 200 || statusCode >= 300) {
    throw new Error(`Ingest endpoint returned HTTP ${statusCode}`);
  }
  return data;
}
