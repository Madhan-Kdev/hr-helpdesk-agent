import { useState } from "react";
import { Info, Mic, SendHorizontal } from "lucide-react";

const SAMPLE_PROMPTS = [
  "What is the annual leave carry-over policy?",
  "How do I request VPN access for remote work?",
  "Check my remaining annual leave balance",
];

export function ChatPlaceholderPanel() {
  const [notice, setNotice] = useState<string | null>(null);

  return (
    <section
      aria-labelledby="assistant-panel-heading"
      className="flex h-full min-h-[460px] flex-col rounded-lg border border-borderToken bg-surface dark:border-slate-800"
    >
      <div className="flex items-center justify-between border-b border-borderToken px-5 py-3.5 dark:border-slate-800">
        <div>
          <h2
            id="assistant-panel-heading"
            className="text-sm font-semibold text-inkPrimary"
          >
            Helpdesk Assistant
          </h2>
          <p className="text-xs text-inkMuted">
            HR Policy &amp; IT Support Workspace
          </p>
        </div>
        <span className="rounded border border-slate-200 bg-subtle px-2 py-0.5 text-[11px] font-medium text-inkSecondary dark:border-slate-700">
          Standby · Phase 1
        </span>
      </div>

      <div className="flex flex-1 flex-col justify-between p-5">
        <div className="space-y-4">
          <div className="rounded-md border border-slate-200 bg-subtle p-4 dark:border-slate-700">
            <div className="flex items-start gap-2.5">
              <Info
                className="mt-0.5 h-4 w-4 shrink-0 text-inkSecondary"
                aria-hidden="true"
              />
              <div className="text-xs leading-relaxed text-inkSecondary">
                <p className="font-medium text-inkPrimary">
                  Interactive assistant is not active in Phase 1
                </p>
                <p className="mt-1">
                  This workspace is the foundational shell for employee
                  inquiries. Policy retrieval (RAG), LLM orchestration, and
                  voice interaction will be connected in upcoming phases.
                </p>
              </div>
            </div>
          </div>

          <div>
            <p className="text-xs font-medium text-inkSecondary">
              Example Future Workflows
            </p>
            <div className="mt-2 flex flex-col gap-2">
              {SAMPLE_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() =>
                    setNotice(
                      `Preview only: "${prompt}" will be processed once RAG and agent workflows are enabled in Phase 2+.`,
                    )
                  }
                  className="rounded-md border border-slate-200 bg-surface px-3 py-2 text-left text-xs text-inkSecondary transition-colors hover:border-slate-300 hover:bg-subtle focus:outline-none focus:ring-2 focus:ring-slate-400 dark:border-slate-700 dark:hover:border-slate-600 dark:focus:ring-slate-500"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>

          {notice && (
            <div
              role="status"
              className="rounded-md border border-slate-200 bg-subtle px-3 py-2 text-xs text-inkSecondary dark:border-slate-700"
            >
              {notice}
            </div>
          )}
        </div>

        <div className="mt-6 border-t border-borderToken pt-4 dark:border-slate-800">
          <label htmlFor="helpdesk-placeholder-input" className="sr-only">
            Helpdesk inquiry input (disabled in Phase 1)
          </label>
          <div className="flex items-center gap-2">
            <input
              id="helpdesk-placeholder-input"
              type="text"
              disabled
              placeholder="Ask an HR policy or IT support question (enabled in Phase 2)..."
              className="w-full rounded-md border border-slate-200 bg-subtle px-3 py-2 text-xs text-inkMuted placeholder:text-inkMuted disabled:cursor-not-allowed dark:border-slate-700"
            />
            <button
              type="button"
              disabled
              aria-label="Voice input unavailable in Phase 1"
              title="Voice input will be enabled in a later phase"
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-slate-200 bg-subtle text-inkMuted disabled:cursor-not-allowed dark:border-slate-700"
            >
              <Mic className="h-4 w-4" aria-hidden="true" />
            </button>
            <button
              type="button"
              disabled
              aria-label="Send inquiry unavailable in Phase 1"
              title="Assistant messaging will be enabled in Phase 2"
              className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-slate-300 px-3 text-xs font-medium text-white disabled:cursor-not-allowed dark:bg-slate-700 dark:text-slate-400"
            >
              <span>Send</span>
              <SendHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}
