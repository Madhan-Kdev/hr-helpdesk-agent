import type { VoiceAudioPayload } from "./voice";

export interface SourceCitation {
  index: number;
  source: string;
  title: string;
  section: string;
  score: number;
  excerpt: string;
}

export type ChatResponseMode =
  | "groq"
  | "retrieval_only"
  | "no_match"
  | "mcp_tool"
  | "mcp_not_found"
  | "mcp_unavailable"
  | "validation_error"
  | "security_blocked"
  | "out_of_scope"
  | "clarification"
  | "error";

export interface ChatResponse {
  answer: string;
  sources: SourceCitation[];
  mode: ChatResponseMode;
  model: string | null;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: SourceCitation[];
  mode?: ChatResponseMode;
  model?: string | null;
  audio?: VoiceAudioPayload | null;
  isVoice?: boolean;
  timestamp: Date;
}

export interface DocumentInfo {
  filename: string;
  title: string;
  category: string;
  chunk_count: number;
  size_bytes: number;
}

export interface DocumentsListResponse {
  total_documents: number;
  total_chunks: number;
  documents: DocumentInfo[];
}

export interface IngestResponse {
  status: string;
  documents_indexed: number;
  chunks_indexed: number;
}
