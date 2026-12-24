# Phase 7 — Stage 7.5: Voice Evaluation Report

Machine-readable output: [`voice_evaluation_results.json`](voice_evaluation_results.json)

## 1. Voice Architecture & Configuration Audited
- **Backend (`backend/app/voice/` & `backend/app/api/routes/voice.py`):**
  - `VOICE_ENABLED=False` (default), `VOICE_STT_PROVIDER="groq"`, `VOICE_STT_MODEL="whisper-large-v3-turbo"`, `VOICE_TTS_PROVIDER="groq"`, `VOICE_TTS_MODEL="canopylabs/orpheus-v1-english"`, `VOICE_TTS_VOICE="troy"`, `VOICE_AUDIO_OUTPUT_FORMAT="wav"`, `VOICE_MAX_AUDIO_BYTES=10485760` (10 MB), `VOICE_MAX_AUDIO_DURATION_SECONDS=60`, `VOICE_TTS_MAX_CHUNK_CHARACTERS=200`, `VOICE_TTS_MAX_CHUNKS=12`, `VOICE_TTS_MAX_TEXT_CHARACTERS=2400`.
- **Frontend (`frontend/src/`):** `useVoiceRecorder.ts`, `useAudioPlayer.ts`, `VoiceControls.tsx`, `AudioResponsePlayer.tsx`, `voiceService.ts`, `audio.ts`, `ChatPanel.tsx`.

---

## 2. Evaluation Metrics (Separated by Mode)

### Mode A — Offline Deterministic (`run_mode_a_audio_and_tts_utilities`)
| Metric | Definition & Denominator | Result |
|---|---|---|
| **Audio Validation Accuracy** | Correct accept/reject decisions / 8 synthetic audio cases (`WAV`, `WebM`, empty, unsupported MIME, ext mismatch, corrupt header, >60s, WebM missing duration) | `1.0` (`8/8`) |
| **WAV Assembly Success Rate** | Valid assembled multi-chunk PCM WAVs / 1 assembly run (`2 x 0.5s @ 24kHz` -> `1.0s`) | `1.0` (`1/1`) |
| **TTS Chunking Compliance Rate** | Chunks <= 200 chars preserving content / 1 multi-sentence run (`2` chunks) | `1.0` (`1/1`) |

### Mode B — Isolated FastAPI + LangGraph Integration (`run_mode_b_isolated_voice_integration`, Mocked STT/TTS/RAG/MCP)
| Metric | Definition & Denominator | Result |
|---|---|---|
| **Voice-to-LangGraph Success Rate** | Passing end-to-end cases / 8 cases (HR RAG+TTS, IT RAG, MCP `E102`, injection, PII, out-of-scope, TTS failure fallback, MCP unavailable) | `1.0` (`8/8`) |
| **Guardrail Preservation Rate** | Injection/OOS/PII/output rules enforced without bypass | `1.0` |
| **Transcript PII Redaction Rate** | Spoken email redacted in `VoiceChatResponse.transcript` | `1.0` |
| **Voice Failure Recovery Rate** | TTS 500 fallback + MCP 503 safe handling | `1.0` |

### Mode C — Controlled Live Provider Status
- **Live Groq STT (`whisper-large-v3-turbo`):** **VERIFIED** in Stage 6.7 with a genuine spoken English WAV (`"What is the annual leave carry over policy?"` → `HTTP 200`, `mode="groq"`, `3.583s`, 4 citations). WER was not computed because no multi-utterance ground-truth speech corpus is stored.
- **Live Groq TTS (`canopylabs/orpheus-v1-english`):** **PENDING** — blocked by Groq Console `model_terms_required` (`HTTP 400`). Not re-called in Stage 7.5.

### Mode D — Frontend & Real-Browser Status
- **Frontend `vitest` (`jsdom` mocks):** **`7 passed (7)`** in [voice.test.tsx](../../frontend/src/__tests__/voice.test.tsx) covering `MediaRecorder`, `getUserMedia` denial, unsupported browser, FormData upload, WAV Blob decode, Play/Replay/cleanup, TTS fallback, and text-chat preservation.
- **Real-Browser / Physical Microphone:** **PENDING** (not tested in a live browser session).

---

## 3. Known Limitations
- Browser `MediaRecorder` WebM blobs that omit EBML `Info -> Duration` are rejected with `HTTP 400` (`UNVERIFIABLE_AUDIO_DURATION`) by design.
- Live Groq Orpheus TTS requires org-admin terms acceptance in Groq Console before live WAV synthesis can be verified.
- No ground-truth multi-speaker speech corpus exists, so WER is not fabricated.
