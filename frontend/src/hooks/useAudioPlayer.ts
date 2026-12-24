import { useCallback, useEffect, useRef, useState } from "react";
import { decodeBase64AudioToBlob } from "../utils/audio";

export function useAudioPlayer() {
  const [activeMessageId, setActiveMessageId] = useState<string | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const objectUrlRef = useRef<string | null>(null);

  const revokeCurrentUrl = useCallback(() => {
    if (objectUrlRef.current) {
      URL.revokeObjectURL(objectUrlRef.current);
      objectUrlRef.current = null;
    }
  }, []);

  const stop = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
      audioRef.current.src = "";
      audioRef.current = null;
    }
    revokeCurrentUrl();
    setIsPlaying(false);
    setActiveMessageId(null);
  }, [revokeCurrentUrl]);

  useEffect(() => {
    return () => {
      stop();
    };
  }, [stop]);

  const playBase64 = useCallback(
    async (
      messageId: string,
      base64Audio: string,
      contentType = "audio/wav",
      { restart = false }: { restart?: boolean } = {},
    ) => {
      setError(null);

      // Toggle pause/resume if already loaded for this message
      if (!restart && activeMessageId === messageId && audioRef.current) {
        if (isPlaying) {
          audioRef.current.pause();
          setIsPlaying(false);
          return;
        }
        try {
          await audioRef.current.play();
          setIsPlaying(true);
        } catch {
          setError("Unable to play audio response.");
          setIsPlaying(false);
        }
        return;
      }

      stop();

      let blob: Blob;
      try {
        blob = decodeBase64AudioToBlob(base64Audio, contentType);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Unable to decode audio response.");
        return;
      }

      const url = URL.createObjectURL(blob);
      objectUrlRef.current = url;

      const audio = new Audio(url);
      audioRef.current = audio;
      setActiveMessageId(messageId);

      audio.onended = () => {
        setIsPlaying(false);
      };
      audio.onerror = () => {
        setError("Audio playback failed for this response.");
        setIsPlaying(false);
      };

      try {
        await audio.play();
        setIsPlaying(true);
      } catch {
        setError("Audio playback was blocked or failed. Click Play to retry.");
        setIsPlaying(false);
      }
    },
    [activeMessageId, isPlaying, stop],
  );

  return {
    activeMessageId,
    isPlaying,
    error,
    playBase64,
    stop,
  };
}
