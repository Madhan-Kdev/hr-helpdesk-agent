import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ChatPanel } from "../components/helpdesk/ChatPanel";
import { sendVoiceChat } from "../services/voiceService";
import { decodeBase64AudioToBlob } from "../utils/audio";

class MockMediaRecorder {
  static isTypeSupported = vi.fn(() => true);
  state: "inactive" | "recording" = "inactive";
  mimeType = "audio/webm";
  ondataavailable: ((e: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;
  onerror: (() => void) | null = null;

  start() {
    this.state = "recording";
  }

  stop() {
    this.state = "inactive";
    if (this.ondataavailable) {
      this.ondataavailable({ data: new Blob(["RIFFtest"], { type: this.mimeType }) });
    }
    if (this.onstop) {
      this.onstop();
    }
  }
}

describe("Stage 6.5 Frontend Voice Recording & Playback", () => {
  const trackStop = vi.fn();
  const createObjectURL = vi.fn(() => "blob:mock-wav-url");
  const revokeObjectURL = vi.fn();
  const audioPlay = vi.fn(() => Promise.resolve());
  const audioPause = vi.fn();

  beforeEach(() => {
    trackStop.mockReset();
    createObjectURL.mockClear();
    revokeObjectURL.mockClear();
    audioPlay.mockClear();
    audioPause.mockClear();

    Object.defineProperty(window, "MediaRecorder", {
      writable: true,
      configurable: true,
      value: MockMediaRecorder,
    });
    Object.defineProperty(navigator, "mediaDevices", {
      writable: true,
      configurable: true,
      value: {
        getUserMedia: vi.fn(() =>
          Promise.resolve({
            getTracks: () => [{ stop: trackStop }],
          }),
        ),
      },
    });
    Object.defineProperty(URL, "createObjectURL", {
      writable: true,
      configurable: true,
      value: createObjectURL,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      writable: true,
      configurable: true,
      value: revokeObjectURL,
    });
    class MockAudio {
      play = audioPlay;
      pause = audioPause;
      currentTime = 0;
      src: string;
      onended: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(url = "") {
        this.src = url;
      }
    }
    Object.defineProperty(window, "Audio", {
      writable: true,
      configurable: true,
      value: MockAudio,
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("decodes base64 WAV into a valid Blob and rejects invalid input", () => {
    const b64 = btoa("RIFF\x24\x00\x00\x00WAVE");
    const blob = decodeBase64AudioToBlob(b64, "audio/wav");
    expect(blob).toBeInstanceOf(Blob);
    expect(blob.type).toBe("audio/wav");
    expect(blob.size).toBeGreaterThan(0);

    expect(() => decodeBase64AudioToBlob("!!!not-base64!!!", "audio/wav")).toThrow();
    expect(() => decodeBase64AudioToBlob("", "audio/wav")).toThrow();
  });

  it("constructs multipart FormData properly in sendVoiceChat", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          transcript: "Carry-over policy?",
          answer: "Up to 5 days.",
          sources: [],
          mode: "groq",
          model: "openai/gpt-oss-120b",
          provider: "groq",
          audio: null,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    const blob = new Blob(["audio"], { type: "audio/webm" });
    const res = await sendVoiceChat({
      file: blob,
      mimeType: "audio/webm",
      includeAudio: true,
      conversationId: "conv-123",
    });

    expect(res.transcript).toBe("Carry-over policy?");
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const [url, init] = fetchSpy.mock.calls[0];
    expect(String(url)).toMatch(/\/api\/v1\/voice\/chat$/);
    const formData = init?.body as FormData;
    expect(formData.get("include_audio")).toBe("true");
    expect(formData.get("conversation_id")).toBe("conv-123");
    expect(formData.get("file")).toBeInstanceOf(File);
  });

  it("disables recording when browser does not support MediaRecorder", () => {
    Object.defineProperty(window, "MediaRecorder", {
      writable: true,
      configurable: true,
      value: undefined,
    });
    render(<ChatPanel />);
    const btn = screen.getByRole("button", {
      name: /Voice recording is not supported in this browser/i,
    });
    expect((btn as HTMLButtonElement).disabled).toBe(true);
  });

  it("shows clear error when microphone permission is denied", async () => {
    (navigator.mediaDevices.getUserMedia as ReturnType<typeof vi.fn>).mockRejectedValueOnce(
      new DOMException("Denied", "NotAllowedError"),
    );
    render(<ChatPanel />);
    fireEvent.click(screen.getByRole("button", { name: "Start voice recording" }));

    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toMatch(/Microphone permission was denied/i);
    });
  });

  it("records, uploads, displays transcript/answer, plays audio, and revokes URL on unmount", async () => {
    const sampleWavB64 = btoa("RIFF\x24\x00\x00\x00WAVEfmt ");
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          transcript: "What is the leave balance for E102?",
          answer: "Employee E102 has 12 remaining annual leave days.",
          sources: [],
          mode: "mcp_tool",
          model: "openai/gpt-oss-120b",
          provider: "groq",
          audio: {
            audio_base64: sampleWavB64,
            audio_status: "generated",
            voice: "troy",
            audio_format: "wav",
            content_type: "audio/wav",
            duration_seconds: 1.5,
            chunk_count: 1,
            audio_size_bytes: 16,
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    const { unmount } = render(<ChatPanel />);
    fireEvent.click(screen.getByRole("button", { name: "Start voice recording" }));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Stop voice recording" })).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: "Stop voice recording" }));

    await waitFor(() => {
      expect(screen.getByText("What is the leave balance for E102?")).toBeTruthy();
      expect(screen.getByText("Employee E102 has 12 remaining annual leave days.")).toBeTruthy();
    });
    expect(trackStop).toHaveBeenCalled();

    // Audio is not auto-played; user clicks Play
    expect(audioPlay).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Play audio response" }));
    await waitFor(() => {
      expect(createObjectURL).toHaveBeenCalledTimes(1);
      expect(audioPlay).toHaveBeenCalledTimes(1);
    });

    unmount();
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:mock-wav-url");
  });

  it("handles TTS failure fallback and backend error safely", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          transcript: "What is the VPN policy?",
          answer: "Submit an IT Access Request ticket.",
          sources: [],
          mode: "groq",
          model: "openai/gpt-oss-120b",
          provider: "groq",
          audio: {
            audio_base64: null,
            audio_status: "failed",
            audio_error: "Audio synthesis is temporarily unavailable.",
            chunk_count: 0,
            audio_size_bytes: 0,
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    render(<ChatPanel />);
    fireEvent.click(screen.getByRole("button", { name: "Start voice recording" }));
    await waitFor(() => screen.getByRole("button", { name: "Stop voice recording" }));
    fireEvent.click(screen.getByRole("button", { name: "Stop voice recording" }));

    await waitFor(() => {
      expect(screen.getByText("Submit an IT Access Request ticket.")).toBeTruthy();
      expect(screen.getByText(/Audio playback unavailable/i)).toBeTruthy();
    });

    // Backend error
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Speech-to-text provider unavailable." }), {
        status: 502,
        headers: { "Content-Type": "application/json" },
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Start voice recording" }));
    await waitFor(() => screen.getByRole("button", { name: "Stop voice recording" }));
    fireEvent.click(screen.getByRole("button", { name: "Stop voice recording" }));

    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toMatch(/Speech-to-text provider unavailable/i);
    });
  });

  it("preserves existing text chat behavior and prevents duplicate concurrent requests", async () => {
    let resolveFetch!: (val: Response) => void;
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(
      () =>
        new Promise<Response>((resolve) => {
          resolveFetch = resolve;
        }),
    );

    render(<ChatPanel />);
    const input = screen.getByLabelText("Ask an HR policy or IT support question");
    fireEvent.change(input, { target: { value: "What is the annual leave policy?" } });
    fireEvent.click(screen.getByRole("button", { name: "Send inquiry" }));

    // While loading, Record Voice and Send are disabled
    expect((screen.getByRole("button", { name: "Send inquiry" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Start voice recording" }) as HTMLButtonElement).disabled).toBe(true);
    expect(fetchSpy).toHaveBeenCalledTimes(1);

    resolveFetch(
      new Response(
        JSON.stringify({
          answer: "Full-time employees accrue 20 days per year.",
          sources: [],
          mode: "groq",
          model: "openai/gpt-oss-120b",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    await waitFor(() => {
      expect(screen.getByText("Full-time employees accrue 20 days per year.")).toBeTruthy();
    });
  });
});
