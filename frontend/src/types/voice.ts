import type { ChatResponseMode, SourceCitation } from "./chat";

export type VoiceAudioStatus = "generated" | "failed" | "skipped";

export interface VoiceAudioPayload {
  audio_base64: string | null;
  audio_status: VoiceAudioStatus;
  audio_error?: string | null;
  provider?: string | null;
  model?: string | null;
  voice?: string | null;
  audio_format?: string | null;
  content_type?: string | null;
  duration_seconds?: number | null;
  chunk_count: number;
  audio_size_bytes: number;
}

export interface VoiceChatResponse {
  transcript: string;
  answer: string;
  sources: SourceCitation[];
  mode: ChatResponseMode;
  model: string | null;
  provider: string;
  duration_seconds?: number | null;
  language?: string | null;
  audio?: VoiceAudioPayload | null;
}

export type VoiceInteractionState =
  | "idle"
  | "recording"
  | "processing"
  | "ready"
  | "playing";
