import { ApiClientError, postFormData } from "./apiClient";
import type { VoiceChatResponse } from "../types/voice";
import { extensionForMimeType } from "../utils/audio";

export interface SendVoiceChatParams {
  file: Blob;
  mimeType: string;
  includeAudio: boolean;
  conversationId?: string;
  signal?: AbortSignal;
}

interface ErrorPayload {
  detail?: string;
  mode?: string;
}

export async function sendVoiceChat({
  file,
  mimeType,
  includeAudio,
  conversationId,
  signal,
}: SendVoiceChatParams): Promise<VoiceChatResponse> {
  const formData = new FormData();
  const ext = extensionForMimeType(mimeType);
  formData.append("file", file, `voice_query${ext}`);
  formData.append("include_audio", includeAudio ? "true" : "false");
  if (conversationId) {
    formData.append("conversation_id", conversationId);
  }

  const { statusCode, data } = await postFormData<VoiceChatResponse & ErrorPayload>(
    "/api/v1/voice/chat",
    formData,
    signal,
  );

  if (statusCode === 400 && data?.mode === "validation_error") {
    return data;
  }

  if (statusCode < 200 || statusCode >= 300) {
    const safeDetail =
      typeof data?.detail === "string" && data.detail.trim()
        ? data.detail.trim()
        : `Voice request failed with HTTP ${statusCode}.`;
    throw new ApiClientError(safeDetail, statusCode);
  }

  return data;
}
