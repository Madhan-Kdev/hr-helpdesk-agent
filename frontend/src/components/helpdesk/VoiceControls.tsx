import { Mic, Square } from "lucide-react";
import { formatRecordingTime, MAX_AUDIO_DURATION_SECONDS } from "../../utils/audio";

interface VoiceControlsProps {
  isSupported: boolean;
  isRecording: boolean;
  isProcessing: boolean;
  disabled: boolean;
  elapsedSeconds: number;
  includeAudio: boolean;
  onToggleIncludeAudio: (next: boolean) => void;
  onStartRecording: () => void;
  onStopRecording: () => void;
}

export function VoiceControls({
  isSupported,
  isRecording,
  isProcessing,
  disabled,
  elapsedSeconds,
  includeAudio,
  onToggleIncludeAudio,
  onStartRecording,
  onStopRecording,
}: VoiceControlsProps) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 pt-2 text-[11px] text-inkSecondary">
      <div className="flex items-center gap-2">
        {!isRecording ? (
          <button
            type="button"
            disabled={!isSupported || disabled || isProcessing}
            onClick={onStartRecording}
            aria-label={
              isSupported
                ? "Start voice recording"
                : "Voice recording is not supported in this browser"
            }
            title={
              isSupported
                ? "Record a voice question"
                : "Voice recording is not supported in this browser"
            }
            className="inline-flex h-7 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 text-[11px] font-medium text-slate-700 transition-colors hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-slate-400 disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
          >
            <Mic className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{isSupported ? "Record Voice" : "Voice Unsupported"}</span>
          </button>
        ) : (
          <button
            type="button"
            onClick={onStopRecording}
            aria-label="Stop voice recording"
            className="inline-flex h-7 items-center gap-1.5 rounded-md border border-rose-300 bg-rose-50 px-2.5 text-[11px] font-medium text-rose-800 transition-colors hover:bg-rose-100 focus:outline-none focus:ring-2 focus:ring-rose-400 dark:border-rose-800 dark:bg-rose-950/60 dark:text-rose-200 dark:hover:bg-rose-900/60"
          >
            <Square className="h-3 w-3 fill-current" aria-hidden="true" />
            <span>Stop</span>
          </button>
        )}

        {isRecording && (
          <span
            role="status"
            aria-live="polite"
            className="tabular-nums font-medium text-rose-700 dark:text-rose-300"
          >
            Recording {formatRecordingTime(elapsedSeconds)} /{" "}
            {formatRecordingTime(MAX_AUDIO_DURATION_SECONDS)}
          </span>
        )}

        {isProcessing && (
          <span role="status" className="text-inkMuted">
            Transcribing &amp; processing voice request…
          </span>
        )}
      </div>

      <label className="inline-flex cursor-pointer items-center gap-1.5 select-none">
        <input
          type="checkbox"
          checked={includeAudio}
          disabled={disabled || isRecording || isProcessing}
          onChange={(e) => onToggleIncludeAudio(e.target.checked)}
          className="h-3.5 w-3.5 rounded border-slate-300 text-slate-900 focus:ring-slate-400 dark:border-slate-600 dark:bg-slate-800"
        />
        <span>Audio reply (WAV)</span>
      </label>
    </div>
  );
}
