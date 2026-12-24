import { useCallback, useEffect, useRef, useState } from "react";
import {
  isVoiceRecordingSupported,
  MAX_AUDIO_BYTES,
  MAX_AUDIO_DURATION_SECONDS,
  normalizeBaseMimeType,
  selectSupportedRecorderMimeType,
} from "../utils/audio";

export interface RecordedAudioResult {
  blob: Blob;
  mimeType: string;
  durationSeconds: number;
}

function mapMediaErrorMessage(err: unknown): string {
  if (err instanceof DOMException) {
    if (err.name === "NotAllowedError" || err.name === "PermissionDeniedError") {
      return "Microphone permission was denied. Please allow microphone access and try again.";
    }
    if (err.name === "NotFoundError" || err.name === "DevicesNotFoundError") {
      return "No microphone was found on this device.";
    }
    if (err.name === "NotReadableError" || err.name === "TrackStartError") {
      return "Microphone is currently in use by another application.";
    }
  }
  return "Unable to access microphone. Please check your device settings.";
}

export function useVoiceRecorder(onAutoStop?: (result: RecordedAudioResult | null) => void) {
  const [isRecording, setIsRecording] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<BlobPart[]>([]);
  const timerRef = useRef<number | null>(null);
  const startTimeRef = useRef<number>(0);
  const stopResolverRef = useRef<((result: RecordedAudioResult | null) => void) | null>(null);
  const autoStopCallbackRef = useRef(onAutoStop);
  autoStopCallbackRef.current = onAutoStop;

  const isSupported = isVoiceRecordingSupported();

  const cleanupMedia = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) {
        track.stop();
      }
      streamRef.current = null;
    }
    recorderRef.current = null;
  }, []);

  useEffect(() => {
    return () => {
      if (recorderRef.current && recorderRef.current.state !== "inactive") {
        try {
          recorderRef.current.stop();
        } catch {
          // ignore cleanup errors on unmount
        }
      }
      cleanupMedia();
    };
  }, [cleanupMedia]);

  const finalizeRecording = useCallback(
    (mimeType: string): RecordedAudioResult | null => {
      const elapsed = Math.max(1, Math.round((Date.now() - startTimeRef.current) / 1000));
      const parts = chunksRef.current;
      chunksRef.current = [];
      cleanupMedia();
      setIsRecording(false);

      const blob = new Blob(parts, { type: mimeType });
      if (blob.size <= 0) {
        setError("Recorded audio was empty. Please speak clearly and try again.");
        return null;
      }
      if (blob.size > MAX_AUDIO_BYTES) {
        setError("Recorded audio exceeds the 10 MB upload limit.");
        return null;
      }
      if (elapsed > MAX_AUDIO_DURATION_SECONDS) {
        setError(`Recording exceeded the ${MAX_AUDIO_DURATION_SECONDS}-second limit.`);
        return null;
      }

      return {
        blob,
        mimeType: normalizeBaseMimeType(blob.type || mimeType),
        durationSeconds: elapsed,
      };
    },
    [cleanupMedia],
  );

  const startRecording = useCallback(async (): Promise<boolean> => {
    if (isRecording || recorderRef.current) {
      return false;
    }
    if (!isVoiceRecordingSupported()) {
      setError("Voice recording is not supported in this browser.");
      return false;
    }

    setError(null);
    setElapsedSeconds(0);
    chunksRef.current = [];

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      setError(mapMediaErrorMessage(err));
      return false;
    }

    const chosenMime = selectSupportedRecorderMimeType();
    let recorder: MediaRecorder;
    try {
      recorder = chosenMime
        ? new MediaRecorder(stream, { mimeType: chosenMime })
        : new MediaRecorder(stream);
    } catch {
      for (const track of stream.getTracks()) {
        track.stop();
      }
      setError("Your browser does not support a compatible audio recording format.");
      return false;
    }

    streamRef.current = stream;
    recorderRef.current = recorder;
    startTimeRef.current = Date.now();
    const effectiveMime = recorder.mimeType || chosenMime || "audio/webm";

    recorder.ondataavailable = (event: BlobEvent) => {
      if (event.data && event.data.size > 0) {
        chunksRef.current.push(event.data);
      }
    };

    recorder.onerror = () => {
      cleanupMedia();
      setIsRecording(false);
      setError("An error occurred while recording audio.");
      if (stopResolverRef.current) {
        const resolve = stopResolverRef.current;
        stopResolverRef.current = null;
        resolve(null);
      }
    };

    recorder.onstop = () => {
      const result = finalizeRecording(effectiveMime);
      if (stopResolverRef.current) {
        const resolve = stopResolverRef.current;
        stopResolverRef.current = null;
        resolve(result);
      } else if (autoStopCallbackRef.current) {
        autoStopCallbackRef.current(result);
      }
    };

    recorder.start(250);
    setIsRecording(true);

    timerRef.current = window.setInterval(() => {
      const secs = Math.floor((Date.now() - startTimeRef.current) / 1000);
      setElapsedSeconds(secs);
      if (secs >= MAX_AUDIO_DURATION_SECONDS && recorder.state === "recording") {
        recorder.stop();
      }
    }, 250);

    return true;
  }, [cleanupMedia, finalizeRecording, isRecording]);

  const stopRecording = useCallback((): Promise<RecordedAudioResult | null> => {
    const recorder = recorderRef.current;
    if (!recorder || recorder.state === "inactive") {
      cleanupMedia();
      setIsRecording(false);
      return Promise.resolve(null);
    }

    return new Promise((resolve) => {
      stopResolverRef.current = resolve;
      recorder.stop();
    });
  }, [cleanupMedia]);

  const clearError = useCallback(() => {
    setError(null);
  }, []);

  return {
    isSupported,
    isRecording,
    elapsedSeconds,
    error,
    startRecording,
    stopRecording,
    clearError,
  };
}
