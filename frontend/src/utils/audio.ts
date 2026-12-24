export const MAX_AUDIO_BYTES = 10 * 1024 * 1024;
export const MAX_AUDIO_DURATION_SECONDS = 60;

const PREFERRED_RECORDER_MIME_TYPES = [
  "audio/webm;codecs=opus",
  "audio/webm",
  "audio/ogg;codecs=opus",
  "audio/ogg",
  "audio/mp4",
];

export function isVoiceRecordingSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof navigator !== "undefined" &&
    Boolean(navigator.mediaDevices?.getUserMedia) &&
    typeof MediaRecorder !== "undefined"
  );
}

export function selectSupportedRecorderMimeType(): string {
  if (typeof MediaRecorder === "undefined") {
    return "audio/webm";
  }
  if (typeof MediaRecorder.isTypeSupported !== "function") {
    return "audio/webm";
  }
  for (const candidate of PREFERRED_RECORDER_MIME_TYPES) {
    if (MediaRecorder.isTypeSupported(candidate)) {
      return candidate;
    }
  }
  return "";
}

export function normalizeBaseMimeType(mimeType: string): string {
  return mimeType.split(";")[0].trim().toLowerCase() || "audio/webm";
}

export function extensionForMimeType(mimeType: string): string {
  const base = normalizeBaseMimeType(mimeType);
  if (base === "audio/ogg") return ".ogg";
  if (base === "audio/mp4" || base === "audio/m4a") return ".m4a";
  if (base === "audio/wav" || base === "audio/wave" || base === "audio/x-wav") return ".wav";
  if (base === "audio/mpeg" || base === "audio/mp3") return ".mp3";
  return ".webm";
}

export function decodeBase64AudioToBlob(
  base64Audio: string,
  contentType = "audio/wav",
): Blob {
  if (!base64Audio || typeof base64Audio !== "string") {
    throw new Error("Audio response payload is empty.");
  }
  let binary: string;
  try {
    binary = atob(base64Audio);
  } catch {
    throw new Error("Unable to decode audio response.");
  }
  if (!binary.length) {
    throw new Error("Decoded audio payload is empty.");
  }
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new Blob([bytes], { type: contentType });
}

export function formatRecordingTime(seconds: number): string {
  const clamped = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}
