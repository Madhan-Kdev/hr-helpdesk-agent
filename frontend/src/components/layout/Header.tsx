import { Building2 } from "lucide-react";
import { ServiceStatusIndicator } from "../status/ServiceStatusIndicator";
import { ThemeToggle } from "../theme/ThemeToggle";
import type { SystemHealthSnapshot } from "../../types/health";
import type { Theme } from "../../types/theme";

interface HeaderProps {
  health: SystemHealthSnapshot;
  onRefreshHealth: () => void;
  theme: Theme;
  onToggleTheme: () => void;
}

export function Header({
  health,
  onRefreshHealth,
  theme,
  onToggleTheme,
}: HeaderProps) {
  return (
    <header className="border-b border-borderToken bg-surface">
      <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-slate-200 bg-slate-900 text-white dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100">
            <Building2 className="h-4 w-4" aria-hidden="true" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-base font-semibold tracking-tight text-inkPrimary">
                HR/IT Helpdesk Agent
              </h1>
              <span className="rounded border border-slate-200 bg-subtle px-1.5 py-0.5 text-[11px] font-medium text-inkSecondary dark:border-slate-700">
                Phase 4 · RAG + MCP
              </span>
            </div>
            <p className="text-xs text-inkMuted">
              Internal Employee Support &amp; Policy Service Portal
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <ServiceStatusIndicator health={health} onRefresh={onRefreshHealth} />
          <ThemeToggle theme={theme} onToggle={onToggleTheme} />
        </div>
      </div>
    </header>
  );
}
