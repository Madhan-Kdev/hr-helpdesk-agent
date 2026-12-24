import { useCallback, useEffect, useState } from "react";
import { FileText, RefreshCw } from "lucide-react";
import { getDocuments, ingestDocuments } from "../../services/chatService";
import type { DocumentsListResponse } from "../../types/chat";

export function DocumentsPanel() {
  const [data, setData] = useState<DocumentsListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [reindexing, setReindexing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDocuments = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const response = await getDocuments(signal);
      setData(response);
    } catch (err) {
      if (signal?.aborted) {
        return;
      }
      setError(
        err instanceof Error ? err.message : "Unable to load policy documents.",
      );
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadDocuments(controller.signal);
    return () => controller.abort();
  }, [loadDocuments]);

  const handleReindex = async () => {
    setReindexing(true);
    setError(null);
    try {
      await ingestDocuments();
      await loadDocuments();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to re-index documents.",
      );
    } finally {
      setReindexing(false);
    }
  };

  return (
    <section
      aria-labelledby="indexed-documents-heading"
      className="rounded-lg border border-borderToken bg-surface dark:border-slate-800"
    >
      <div className="flex items-center justify-between gap-2 border-b border-borderToken px-5 py-3.5 dark:border-slate-800">
        <div>
          <h2
            id="indexed-documents-heading"
            className="text-sm font-semibold text-inkPrimary"
          >
            Indexed Policy Documents
          </h2>
          <p className="text-xs text-inkMuted">
            {data
              ? `${data.total_documents} documents · ${data.total_chunks} searchable chunks`
              : "Knowledge base sources for RAG retrieval"}
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleReindex()}
          disabled={reindexing || loading}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-slate-400 disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${reindexing ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          <span>{reindexing ? "Indexing…" : "Re-index"}</span>
        </button>
      </div>

      {error && (
        <div
          role="alert"
          className="border-b border-rose-200 bg-rose-50 px-5 py-2.5 text-xs text-rose-700 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-300"
        >
          {error}
        </div>
      )}

      {loading && !data ? (
        <div className="px-5 py-6 text-xs text-inkMuted">
          Loading indexed policy documents…
        </div>
      ) : data && data.documents.length > 0 ? (
        <ul className="divide-y divide-slate-200 dark:divide-slate-800">
          {data.documents.map((doc) => (
            <li
              key={doc.filename}
              className="flex items-start justify-between gap-3 px-5 py-3"
            >
              <div className="flex min-w-0 items-start gap-2.5">
                <FileText
                  className="mt-0.5 h-4 w-4 shrink-0 text-inkMuted"
                  aria-hidden="true"
                />
                <div className="min-w-0">
                  <p className="truncate text-xs font-medium text-inkPrimary">
                    {doc.title}
                  </p>
                  <p className="truncate text-[11px] text-inkMuted">
                    {doc.filename} · {doc.chunk_count} chunks
                  </p>
                </div>
              </div>
              <span className="shrink-0 rounded border border-slate-200 bg-subtle px-1.5 py-0.5 text-[10px] font-medium text-inkSecondary dark:border-slate-700">
                {doc.category}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <div className="px-5 py-6 text-xs text-inkMuted">
          No policy documents found in the documents directory.
        </div>
      )}
    </section>
  );
}
