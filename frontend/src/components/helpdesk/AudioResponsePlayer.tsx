import { Pause, Play, RotateCcw, Volume2, VolumeX } from "lucide-react";
import type { VoiceAudioPayload } from "../../types/voice";

interface AudioResponsePlayerProps {
  messageId: string;
  audio?: VoiceAudioPayload | null;
  isActive: boolean;
  isPlaying: boolean;
  playbackError: string | null;
  onTogglePlay: (messageId: string, base64: string, contentType: string) => void;
  onReplay: (messageId: string, base64: string, contentType: string) => void;
}

export function AudioResponsePlayer({
  messageId,
  audio,
  isActive,
  isPlaying,
  playbackError,
  onTogglePlay,
  onReplay,
}: AudioResponsePlayerProps) {
  if (!audio || audio.audio_status === "skipped") {
    return null;
  }

  if (audio.audio_status === "failed") {
    return (
      <div
        role="status"
        className="flex items-center gap-1.5 rounded border border-slate-200 bg-surface px-2.5 py-1.5 text-[11px] text-inkMuted dark:border-slate-700"
      >
        <VolumeX className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>Audio playback unavailable — showing text response.</span>
      </div>
    );
  }

  if (!audio.audio_base64) {
    return null;
  }

  const contentType = audio.content_type || "audio/wav";
  const base64 = audio.audio_base64;

  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 bg-surface px-2.5 py-1.5 text-[11px] dark:border-slate-700">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => onTogglePlay(messageId, base64, contentType)}
            aria-label={isActive && isPlaying ? "Pause audio response" : "Play audio response"}
            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 transition-colors hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-slate-400 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
          >
            {isActive && isPlaying ? (
              <>
                <Pause className="h-3 w-3" aria-hidden="true" />
                <span>Pause</span>
              </>
            ) : (
              <>
                <Play className="h-3 w-3" aria-hidden="true" />
                <span>Play</span>
              </>
            )}
          </button>

          <button
            type="button"
            onClick={() => onReplay(messageId, base64, contentType)}
            aria-label="Replay audio response"
            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 transition-colors hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-slate-400 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
          >
            <RotateCcw className="h-3 w-3" aria-hidden="true" />
            <span>Replay</span>
          </button>
        </div>

        <div className="flex items-center gap-1.5 text-[10px] text-inkMuted">
          <Volume2 className="h-3 w-3" aria-hidden="true" />
          <span>
            {audio.voice || "voice"} · {(audio.audio_format || "wav").toUpperCase()}
            {typeof audio.duration_seconds === "number"
              ? ` · ${audio.duration_seconds.toFixed(1)}s`
              : ""}
          </span>
        </div>
      </div>

      {isActive && playbackError && (
        <p role="alert" className="text-[11px] text-rose-700 dark:text-rose-300">
          {playbackError}
        </p>
      )}
    </div>
  );
}
