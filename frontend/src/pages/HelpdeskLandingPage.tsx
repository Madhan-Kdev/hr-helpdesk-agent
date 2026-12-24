import { Header } from "../components/layout/Header";
import { SupportDomainsPanel } from "../components/helpdesk/SupportDomainsPanel";
import { DocumentsPanel } from "../components/helpdesk/DocumentsPanel";
import { ChatPanel } from "../components/helpdesk/ChatPanel";
import { useHealthStatus } from "../hooks/useHealthStatus";
import { useTheme } from "../hooks/useTheme";
import { formatTimestamp } from "../utils/formatters";

export function HelpdeskLandingPage() {
  const { snapshot, refresh } = useHealthStatus();
  const { theme, toggleTheme } = useTheme();

  return (
    <div className="flex min-h-screen flex-col bg-app text-inkPrimary">
      <Header
        health={snapshot}
        onRefreshHealth={refresh}
        theme={theme}
        onToggleTheme={toggleTheme}
      />

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
        <section
          aria-labelledby="portal-overview-heading"
          className="mb-6 rounded-lg border border-borderToken bg-surface px-5 py-4 dark:border-slate-800"
        >
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2
                id="portal-overview-heading"
                className="text-sm font-semibold text-inkPrimary"
              >
                Enterprise HR &amp; IT Support Portal
              </h2>
              <p className="mt-1 max-w-3xl text-xs leading-relaxed text-inkSecondary">
                Query indexed HR and IT policy documents with source citations.
                Retrieval-augmented generation (RAG) is active in Phase 2; set{" "}
                <code className="rounded bg-subtle px-1 py-0.5 text-[11px]">
                  GROQ_API_KEY
                </code>{" "}
                to enable synthesized LLM responses.
              </p>
            </div>

            <dl className="flex shrink-0 items-center gap-4 border-t border-slate-100 pt-3 text-xs dark:border-slate-800 sm:border-t-0 sm:pt-0">
              <div>
                <dt className="text-[11px] text-inkMuted">API Service</dt>
                <dd className="font-medium text-inkPrimary">
                  {snapshot.api ? snapshot.api.status : snapshot.state}
                </dd>
              </div>
              <div className="h-6 w-px bg-slate-200 dark:bg-slate-700" aria-hidden="true" />
              <div>
                <dt className="text-[11px] text-inkMuted">Database</dt>
                <dd className="font-medium text-inkPrimary">
                  {snapshot.database
                    ? snapshot.database.database
                    : snapshot.state === "checking"
                      ? "checking"
                      : "unavailable"}
                </dd>
              </div>
              <div className="hidden h-6 w-px bg-slate-200 dark:bg-slate-700 sm:block" aria-hidden="true" />
              <div className="hidden sm:block">
                <dt className="text-[11px] text-inkMuted">Last Checked</dt>
                <dd className="font-medium tabular-nums text-inkPrimary">
                  {formatTimestamp(snapshot.lastCheckedAt)}
                </dd>
              </div>
            </dl>
          </div>
        </section>

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="space-y-6 lg:col-span-5">
            <DocumentsPanel />
            <SupportDomainsPanel />
          </div>
          <div className="lg:col-span-7">
            <ChatPanel />
          </div>
        </div>
      </main>

      <footer className="border-t border-borderToken bg-surface dark:border-slate-800">
        <div className="mx-auto flex max-w-7xl flex-col gap-1 px-4 py-3 text-xs text-inkMuted sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
          <span>HR/IT Helpdesk Agent · Internal Enterprise Portal</span>
          <span>Phase 2: Policy Knowledge Base &amp; RAG Chat</span>
        </div>
      </footer>
    </div>
  );
}
