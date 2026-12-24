import { RefreshCw } from "lucide-react";
import type { ServiceHealthState, SystemHealthSnapshot } from "../../types/health";
import { formatTimestamp } from "../../utils/formatters";

interface ServiceStatusIndicatorProps {
  health: SystemHealthSnapshot;
  onRefresh: () => void;
}

const STATE_STYLES: Record<
  ServiceHealthState,
  { dot: string; badge: string; label: string }
> = {
  checking: {
    dot: "bg-amber-500",
    badge:
      "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-800/70 dark:bg-amber-950/60 dark:text-amber-300",
    label: "Checking Services",
  },
  healthy: {
    dot: "bg-emerald-600 dark:bg-emerald-400",
    badge:
      "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300",
    label: "All Systems Operational",
  },
  degraded: {
    dot: "bg-amber-600 dark:bg-amber-400",
    badge:
      "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-800/70 dark:bg-amber-950/60 dark:text-amber-300",
    label: "API Online · DB Disconnected",
  },
  offline: {
    dot: "bg-rose-600 dark:bg-rose-400",
    badge:
      "border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-800/70 dark:bg-rose-950/60 dark:text-rose-300",
    label: "Backend Unreachable",
  },
};

export function ServiceStatusIndicator({
  health,
  onRefresh,
}: ServiceStatusIndicatorProps) {
  const style = STATE_STYLES[health.state];
  const isChecking = health.state === "checking";

  return (
    <div className="flex flex-wrap items-center gap-2">
      <div
        className={`inline-flex items-center gap-2 rounded-md border px-2.5 py-1 text-xs font-medium ${style.badge}`}
        role="status"
        aria-live="polite"
      >
        <span className={`h-2 w-2 rounded-full ${style.dot}`} aria-hidden="true" />
        <span>{style.label}</span>
        {health.api && (
          <span className="hidden border-l border-current/20 pl-2 text-[11px] opacity-80 sm:inline tabular-nums">
            v{health.api.api_version}
          </span>
        )}
      </div>

      <button
        type="button"
        onClick={onRefresh}
        disabled={isChecking}
        title={`Last checked: ${formatTimestamp(health.lastCheckedAt)}`}
        aria-label="Refresh service status"
        className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-slate-400 focus:ring-offset-1 disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700 dark:focus:ring-slate-500 dark:focus:ring-offset-slate-900"
      >
        <RefreshCw
          className={`h-3.5 w-3.5 ${isChecking ? "animate-spin" : ""}`}
          aria-hidden="true"
        />
        <span>Refresh</span>
      </button>
    </div>
  );
}
