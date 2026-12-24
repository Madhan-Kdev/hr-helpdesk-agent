import { useCallback, useState, type FormEvent } from "react";
import {
  AlertCircle,
  BookOpen,
  Mic,
  SendHorizontal,
  Trash2,
} from "lucide-react";
import { useAudioPlayer } from "../../hooks/useAudioPlayer";
import {
  useVoiceRecorder,
  type RecordedAudioResult,
} from "../../hooks/useVoiceRecorder";
import { askHelpdesk } from "../../services/chatService";
import { sendVoiceChat } from "../../services/voiceService";
import type { ChatMessage, ChatResponseMode } from "../../types/chat";
import { formatTimestamp } from "../../utils/formatters";
import { AudioResponsePlayer } from "./AudioResponsePlayer";
import { VoiceControls } from "./VoiceControls";

const SAMPLE_PROMPTS = [
  "What is the annual leave carry-over policy?",
  "How do I request VPN access for remote work?",
  "What is the leave balance for employee E102?",
  "Show employee details for E102",
];

const MODE_LABELS: Record<ChatResponseMode, string> = {
  groq: "Groq LLM · Grounded",
  retrieval_only: "RAG · Retrieval Only",
  no_match: "No Policy Match",
  mcp_tool: "MCP · Employee Data",
  mcp_not_found: "MCP · Not Found",
  mcp_unavailable: "MCP · Unavailable",
  validation_error: "Input · Validation",
  security_blocked: "Security · Blocked",
  out_of_scope: "Scope · HR/IT Only",
  clarification: "Clarification",
  error: "System Error",
};

const SECURITY_MODES = new Set<ChatResponseMode>([
  "validation_error",
  "security_blocked",
  "out_of_scope",
  "clarification",
]);

export function ChatPanel() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [processingVoice, setProcessingVoice] = useState(false);
  const [includeAudio, setIncludeAudio] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const audioPlayer = useAudioPlayer();

  const handleVoiceSubmission = useCallback(
    async (recorded: RecordedAudioResult | null) => {
      if (!recorded || processingVoice || loading) {
        return;
      }

      setProcessingVoice(true);
      setError(null);

      try {
        const response = await sendVoiceChat({
          file: recorded.blob,
          mimeType: recorded.mimeType,
          includeAudio,
        });

        const now = new Date();
        const userMsg: ChatMessage = {
          id: `voice-user-${now.getTime()}`,
          role: "user",
          content: response.transcript,
          isVoice: true,
          timestamp: now,
        };
        const assistantMsg: ChatMessage = {
          id: `voice-assistant-${now.getTime() + 1}`,
          role: "assistant",
          content: response.answer,
          sources: response.sources,
          mode: response.mode,
          model: response.model,
          audio: response.audio ?? null,
          isVoice: true,
          timestamp: new Date(),
        };
        setMessages((prev) => [...prev, userMsg, assistantMsg]);
      } catch (err) {
        setError(
          err instanceof Error
            ? err.message
            : "Unable to process voice request.",
        );
      } finally {
        setProcessingVoice(false);
      }
    },
    [includeAudio, loading, processingVoice],
  );

  const recorder = useVoiceRecorder((autoResult) => {
    void handleVoiceSubmission(autoResult);
  });

  const isBusy = loading || processingVoice || recorder.isRecording;

  const submitQuestion = async (rawQuestion: string) => {
    const question = rawQuestion.trim();
    if (question.length < 2 || isBusy) {
      return;
    }

    const userMsg: ChatMessage = {
      id: `user-${Date.now()}`,
      role: "user",
      content: question,
      timestamp: new Date(),
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);
    setError(null);

    try {
      const response = await askHelpdesk(question);
      const assistantMsg: ChatMessage = {
        id: `assistant-${Date.now()}`,
        role: "assistant",
        content: response.answer,
        sources: response.sources,
        mode: response.mode,
        model: response.model,
        timestamp: new Date(),
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to reach the helpdesk chat API.",
      );
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void submitQuestion(input);
  };

  return (
    <section
      aria-labelledby="assistant-panel-heading"
      className="flex h-full min-h-[540px] flex-col rounded-lg border border-borderToken bg-surface dark:border-slate-800"
    >
      <div className="flex items-center justify-between gap-2 border-b border-borderToken px-5 py-3.5 dark:border-slate-800">
        <div>
          <h2
            id="assistant-panel-heading"
            className="text-sm font-semibold text-inkPrimary"
          >
            Helpdesk Assistant
          </h2>
          <p className="text-xs text-inkMuted">
            Source-backed HR Policy &amp; IT Support Retrieval (RAG)
          </p>
        </div>

        <div className="flex items-center gap-2">
          {messages.length > 0 && (
            <button
              type="button"
              onClick={() => {
                audioPlayer.stop();
                recorder.clearError();
                setMessages([]);
                setError(null);
              }}
              aria-label="Clear conversation"
              className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-600 transition-colors hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700"
            >
              <Trash2 className="h-3 w-3" aria-hidden="true" />
              <span>Clear</span>
            </button>
          )}
          <span className="rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-800 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300">
            Active · RAG + MCP
          </span>
        </div>
      </div>

      <div className="flex flex-1 flex-col justify-between p-5">
        <div className="max-h-[460px] space-y-4 overflow-y-auto pr-1">
          {messages.length === 0 ? (
            <div className="space-y-4">
              <div className="rounded-md border border-slate-200 bg-subtle p-4 dark:border-slate-700">
                <p className="text-xs font-medium text-inkPrimary">
                  Ask a question about HR or IT policies
                </p>
                <p className="mt-1 text-xs leading-relaxed text-inkSecondary">
                  Responses are grounded in the indexed documents shown on the
                  left with inline source citations. If{" "}
                  <code className="rounded bg-white px-1 py-0.5 text-[11px] dark:bg-slate-900">
                    GROQ_API_KEY
                  </code>{" "}
                  is not set, the backend returns direct policy excerpts in
                  retrieval-only mode.
                </p>
              </div>

              <div>
                <p className="text-xs font-medium text-inkSecondary">
                  Suggested Questions
                </p>
                <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {SAMPLE_PROMPTS.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      disabled={isBusy}
                      onClick={() => void submitQuestion(prompt)}
                      className="rounded-md border border-slate-200 bg-surface px-3 py-2 text-left text-xs text-inkSecondary transition-colors hover:border-slate-300 hover:bg-subtle focus:outline-none focus:ring-2 focus:ring-slate-400 disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:hover:border-slate-600 dark:focus:ring-slate-500"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                className={
                  msg.role === "user"
                    ? "ml-auto max-w-[85%] rounded-md border border-slate-200 bg-slate-900 px-3.5 py-2.5 text-xs text-white dark:border-slate-700 dark:bg-slate-800"
                    : "max-w-[95%] space-y-2.5 rounded-md border border-slate-200 bg-subtle px-4 py-3 text-xs text-inkPrimary dark:border-slate-700"
                }
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] opacity-75">
                  <span className="inline-flex items-center gap-1 font-medium uppercase tracking-wide">
                    {msg.isVoice && <Mic className="h-3 w-3" aria-hidden="true" />}
                    <span>{msg.role === "user" ? (msg.isVoice ? "You (Voice)" : "You") : "Helpdesk Assistant"}</span>
                  </span>
                  <div className="flex items-center gap-2">
                    {msg.mode && (
                      <span
                        className={
                          SECURITY_MODES.has(msg.mode)
                            ? "rounded border border-amber-300/80 bg-amber-50/80 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-300"
                            : "rounded border border-slate-300/60 bg-white/70 px-1.5 py-0.5 text-[10px] font-medium text-slate-700 dark:border-slate-600 dark:bg-slate-900/60 dark:text-slate-300"
                        }
                      >
                        {MODE_LABELS[msg.mode]}
                        {msg.model ? ` (${msg.model})` : ""}
                      </span>
                    )}
                    <span className="tabular-nums">
                      {formatTimestamp(msg.timestamp)}
                    </span>
                  </div>
                </div>

                <p className="whitespace-pre-wrap leading-relaxed">
                  {msg.content}
                </p>

                {msg.role === "assistant" && msg.audio && (
                  <AudioResponsePlayer
                    messageId={msg.id}
                    audio={msg.audio}
                    isActive={audioPlayer.activeMessageId === msg.id}
                    isPlaying={audioPlayer.isPlaying}
                    playbackError={audioPlayer.error}
                    onTogglePlay={(id, b64, ct) => void audioPlayer.playBase64(id, b64, ct)}
                    onReplay={(id, b64, ct) =>
                      void audioPlayer.playBase64(id, b64, ct, { restart: true })
                    }
                  />
                )}

                {msg.sources && msg.sources.length > 0 && (
                  <div className="border-t border-slate-200 pt-2.5 dark:border-slate-700">
                    <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-medium text-inkSecondary">
                      <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Policy Sources ({msg.sources.length})</span>
                    </div>
                    <ul className="space-y-1.5">
                      {msg.sources.map((src) => (
                        <li
                          key={`${msg.id}-${src.index}`}
                          className="rounded border border-slate-200 bg-surface px-2.5 py-1.5 text-[11px] dark:border-slate-700"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-1">
                            <span className="font-medium text-inkPrimary">
                              [{src.index}] {src.source} — {src.section}
                            </span>
                            <span className="tabular-nums text-[10px] text-inkMuted">
                              score {src.score.toFixed(2)}
                            </span>
                          </div>
                          <p className="mt-0.5 line-clamp-2 text-inkSecondary">
                            {src.excerpt}
                          </p>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ))
          )}

          {loading && (
            <div
              role="status"
              className="max-w-[75%] rounded-md border border-slate-200 bg-subtle px-4 py-3 text-xs text-inkMuted dark:border-slate-700"
            >
              Searching policy documents…
            </div>
          )}

          {(error || recorder.error) && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-300"
            >
              <AlertCircle
                className="mt-0.5 h-4 w-4 shrink-0"
                aria-hidden="true"
              />
              <span>{recorder.error || error}</span>
            </div>
          )}
        </div>

        <form
          onSubmit={handleSubmit}
          className="mt-5 border-t border-borderToken pt-4 dark:border-slate-800"
        >
          <label htmlFor="helpdesk-chat-input" className="sr-only">
            Ask an HR policy or IT support question
          </label>
          <div className="flex items-center gap-2">
            <input
              id="helpdesk-chat-input"
              type="text"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              disabled={isBusy}
              placeholder="Ask an HR policy or IT support question..."
              className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-slate-400 focus:outline-none focus:ring-2 focus:ring-slate-300 disabled:cursor-not-allowed disabled:opacity-60 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 dark:placeholder:text-slate-400 dark:focus:border-slate-500 dark:focus:ring-slate-600"
            />
            <button
              type="submit"
              disabled={isBusy || input.trim().length < 2}
              aria-label="Send inquiry"
              className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-slate-900 px-3 text-xs font-medium text-white transition-colors hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-slate-400 disabled:cursor-not-allowed disabled:bg-slate-300 dark:bg-slate-100 dark:text-slate-900 dark:hover:bg-slate-200 dark:disabled:bg-slate-700 dark:disabled:text-slate-400"
            >
              <span>Send</span>
              <SendHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
          <VoiceControls
            isSupported={recorder.isSupported}
            isRecording={recorder.isRecording}
            isProcessing={processingVoice}
            disabled={loading}
            elapsedSeconds={recorder.elapsedSeconds}
            includeAudio={includeAudio}
            onToggleIncludeAudio={setIncludeAudio}
            onStartRecording={() => {
              audioPlayer.stop();
              setError(null);
              void recorder.startRecording();
            }}
            onStopRecording={() => {
              void recorder.stopRecording().then((result) => {
                if (result) {
                  void handleVoiceSubmission(result);
                }
              });
            }}
          />
        </form>
      </div>
    </section>
  );
}
