# Voice Integration Architecture (Phase 6 — Complete Backend & React UI)

> **Phase 6 Status:** Voice foundation (`/capabilities`, `/health`), Speech-to-Text (`POST /api/v1/voice/transcribe` via Groq `whisper-large-v3-turbo`), LangGraph Voice Chat (`POST /api/v1/voice/chat`) with Phase 5 guardrails, Text-to-Speech (`GroqTTSProvider` via `canopylabs/orpheus-v1-english` + sentence-aware chunking + in-memory WAV assembly), and React recording/playback UI (`useVoiceRecorder`, `useAudioPlayer`, `VoiceControls`, `AudioResponsePlayer`) are **implemented**.

---

## 1. Selected Providers & Justification

### Speech-to-Text (STT): Groq (`whisper-large-v3-turbo`)
- **Why selected:** Already available on the project's configured Groq API platform (`https://api.groq.com/openai/v1/audio/transcriptions`), verified in `GET /models`, requires no new SDK (`httpx` is already installed), supports browser-friendly formats (`wav`, `mp3`, `webm`, `ogg`, `mp4`, `flac`), and reuses `GROQ_API_KEY`.
- **Supported model:** `whisper-large-v3-turbo` (multilingual, low-latency Whisper variant).

### Text-to-Speech (TTS): Groq (`canopylabs/orpheus-v1-english`)
- **Why selected:** Available on the same Groq OpenAI-compatible API (`https://api.groq.com/openai/v1/audio/speech`), verified in `GET /models`, outputs browser-playable `wav` audio, supports selectable voice personas (default: `troy`), and reuses `GROQ_API_KEY` (with optional `VOICE_TTS_API_KEY` override for alternative providers).

---

## 2. Environment Variables

Defined in `backend/app/core/config.py` and documented in `.env.example`:

| Variable | Default | Mandatory | Description |
|---|---|---|---|
| `VOICE_ENABLED` | `false` | No | Master toggle for voice endpoints/providers |
| `VOICE_STT_PROVIDER` | `groq` | No | STT provider identifier |
| `VOICE_STT_MODEL` | `whisper-large-v3-turbo` | No | STT model ID |
| `VOICE_TTS_PROVIDER` | `groq` | No | TTS provider identifier |
| `VOICE_TTS_MODEL` | `canopylabs/orpheus-v1-english` | No | TTS model ID |
| `VOICE_TTS_VOICE` | `troy` | No | TTS voice persona |
| `VOICE_TTS_API_KEY` | `""` | No | Optional separate TTS key; reuses `GROQ_API_KEY` when empty |
| `VOICE_AUDIO_OUTPUT_FORMAT` | `wav` | No | Output audio format |
| `VOICE_MAX_AUDIO_BYTES` | `10485760` (10 MB) | No | Max uploaded audio payload size |
| `VOICE_MAX_AUDIO_DURATION_SECONDS` | `60` | No | Max intended audio clip duration |
| `VOICE_PROVIDER_TIMEOUT_SECONDS` | `30.0` | No | HTTP timeout for STT/TTS requests |
| `VOICE_ALLOWED_CONTENT_TYPES` | `audio/wav,...` | No | Allowed upload MIME types |

> **Credentials:** `GROQ_API_KEY` is required when `VOICE_ENABLED=true` with `groq` providers. Never expose API keys via `VITE_*` frontend variables.

---

## 3. Backend Voice Architecture & Provider Abstractions

```text
backend/app/voice/
├── __init__.py
├── exceptions.py          # VoiceError, VoiceConfigurationError, AudioValidationError, VoiceStageNotImplementedError
├── schemas.py             # AudioValidationResult, VoiceCapabilitiesResponse, VoiceHealthResponse
├── audio_validator.py     # MIME type, non-empty, and byte-size validation
├── service.py             # VoiceService orchestration + get_voice_service dependency
└── providers/
    ├── base.py            # BaseSTTProvider, BaseTTSProvider (swappable ABCs)
    ├── stt/groq_stt.py    # GroqSTTProvider (Stage 6.1 config/readiness; transcribe deferred to 6.2)
    └── tts/groq_tts.py    # GroqTTSProvider (Stage 6.1 config/readiness; synthesize deferred to 6.2)
```

- FastAPI route handlers (`backend/app/api/routes/voice.py`) delegate all logic to `VoiceService`.
- Replacing Groq with another STT/TTS vendor requires only adding a new `BaseSTTProvider` or `BaseTTSProvider` subclass and registering it in `VoiceService`.

---

## 4. API Endpoints (Stage 6.1 & Stage 6.2)

- `GET /api/v1/voice/capabilities` — Returns non-sensitive configuration flags (`voice_enabled`, provider/model names, `stt_configured`, `tts_configured`, upload limits, `transcription_available` when `VOICE_ENABLED && stt_configured`, `synthesis_available: false`).
- `GET /api/v1/voice/health` — Validates provider configuration without making paid API calls (`HTTP 200` for `disabled` or `healthy`; `HTTP 503` for `unhealthy`).
- `POST /api/v1/voice/transcribe` — Accepts `multipart/form-data` (`file`), validates audio metadata, filename/extension consistency, and container magic bytes (`validate_audio_content`), and transcribes via `GroqSTTProvider.transcribe()` (`https://api.groq.com/openai/v1/audio/transcriptions`, `whisper-large-v3-turbo`, `verbose_json`).
  - **Response (`VoiceTranscribeResponse`):** `transcript`, `provider`, `model`, `duration_seconds`, `language`, `content_type`, `size_bytes`.
  - **Error Mapping:** `503` (voice disabled / missing credentials), `400` (empty/malformed/mismatched content), `413` (exceeds `VOICE_MAX_AUDIO_BYTES`), `415` (unsupported MIME or extension), `422` (empty transcript), `429` (provider rate limit), `502` (provider auth/network/server/JSON error), `504` (timeout).
- `POST /api/v1/voice/chat` — Accepts `multipart/form-data` (`file`, optional `conversation_id`, optional `include_audio=false`), runs audio validation + `GroqSTTProvider.transcribe()`, and routes the resulting transcript through the existing `run_helpdesk_agent()` LangGraph workflow (via `run_in_threadpool`) with all Phase 5 guardrails (`validate_input`, `detect_prompt_injection`, `detect_and_redact_pii`, `check_request_scope`, `inspect_output`).
  - **Optional TTS (`include_audio=true`):** Passes only the final output-inspected `answer` to `VoiceService.synthesize_speech()`, chunks text at sentence boundaries (`<= 200` chars per Groq Orpheus request, max `VOICE_TTS_MAX_CHUNKS=12`), validates and assembles PCM WAV chunks in memory (`wav_utils.py`), and attaches `audio` (`audio_base64`, `audio_status="generated"`, `provider`, `model`, `voice`, `audio_format`, `content_type`, `duration_seconds`, `chunk_count`, `audio_size_bytes`).
  - **TTS Failure Fallback:** If TTS fails, the HTTP 200 text response (`transcript`, `answer`, `sources`, `mode`, `model`) is preserved with `audio.audio_status="failed"` and a safe `audio_error`.
  - **Payload Trade-off:** Base64-encoded WAV inside JSON preserves the single-request `/api/v1/voice/chat` contract and avoids permanent disk storage at the cost of ~33% payload size overhead.
  - **Status Mapping:** `200` (normal, `security_blocked`, `out_of_scope`, `clarification`, `no_match`, `mcp_not_found`), `400` (`validation_error` / invalid audio), `413` (too large), `415` (unsupported media), `422` (empty transcript), `429` (rate limit), `500` (`error`), `502`/`504` (STT provider errors), `503` (voice disabled / unconfigured / `mcp_unavailable`).

---

## 5. Mandatory Security Execution Flow (Stage 6.2+ Design)

Voice will reuse the Phase 5 `SecurityService` and LangGraph guardrails without duplication:

```text
Audio Input
  → Audio Validation (MIME, size, duration)
  → Speech-to-Text (Groq Whisper)
  → Transcribed Text
  → Existing LangGraph Security Pipeline (validate_input → detect_prompt_injection → detect_and_redact_pii → check_request_scope)
  → Existing RAG / MCP / Groq Workflow
  → Output Inspection (inspect_output)
  → Text Response
  → Text-to-Speech (Groq Orpheus)
```

Raw audio is **never** sent directly to the LLM, and transcribed text **never** bypasses Phase 5 guardrails.

---

## 6. Frontend Integration (Implemented in Stage 6.5)

- **`frontend/src/components/helpdesk/ChatPanel.tsx`:** Integrates `useVoiceRecorder`, `useAudioPlayer`, `VoiceControls`, and `AudioResponsePlayer` while preserving text chat, themes, and chat history.
- **`frontend/src/services/voiceService.ts` & `apiClient.ts`:** `sendVoiceChat` uploads multipart `FormData` (`file`, `include_audio`, optional `conversation_id`) via `postFormData`.
- **`frontend/src/utils/audio.ts` & `frontend/src/types/voice.ts`:** Handles `MediaRecorder` MIME selection, 10 MB / 60s limits, and safe base64 WAV decoding (`decodeBase64AudioToBlob`) with object URL revocation.

---

## 7. Provider Pricing, Caveats & Known Limitations

- **Pricing / Usage:** Groq `whisper-large-v3-turbo` (~$0.04/hour) and `canopylabs/orpheus-v1-english` (~$22.00/million characters) are usage-billed beyond Groq free-tier developer limits.
- **TTS Terms Acceptance Requirement:** `canopylabs/orpheus-v1-english` requires explicit model terms acceptance in Groq Console (`https://console.groq.com/playground?model=canopylabs%2Forpheus-v1-english`) by an org admin before live TTS requests succeed (`HTTP 400 model_terms_required` until accepted).
- **Character limit & chunking:** `VOICE_TTS_MAX_CHUNK_CHARACTERS=200` enforces the 200-character per-request limit; `text_chunker.py` splits at sentence boundaries and `wav_utils.py` assembles compatible PCM WAV chunks in memory.
- **Streamed WebM & MP3 caveats:** Browser `MediaRecorder` WebM blobs that omit EBML `Info -> Duration` are rejected with `HTTP 400` (`UNVERIFIABLE_AUDIO_DURATION`); VBR (`Xing`/`Info`/`VBRI`) and MPEG-2/2.5 MP3s are rejected as unverifiable.
- **Verification & Running Tests:**
  - Backend non-integration: `pytest -m "not integration" -v` (inside `backend/`).
  - Database integration: `RUN_INTEGRATION_TESTS=1 pytest -m integration -v` (inside `backend/`).
  - Frontend tests & build: `npm test`, `npx tsc --noEmit`, `npm run build` (inside `frontend/`).
