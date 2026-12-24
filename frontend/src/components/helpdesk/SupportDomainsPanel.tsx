import { FileText, Laptop, ShieldCheck, UserCheck } from "lucide-react";

interface SupportDomain {
  id: string;
  title: string;
  description: string;
  phaseLabel: string;
  icon: typeof FileText;
}

const SUPPORT_DOMAINS: SupportDomain[] = [
  {
    id: "hr-policy",
    title: "HR Policies & Benefits",
    description:
      "Source-backed answers from internal employee handbooks, leave policies, and remote work guidelines.",
    phaseLabel: "Active · Phase 2 (RAG)",
    icon: FileText,
  },
  {
    id: "it-support",
    title: "IT Service & Access Support",
    description:
      "Troubleshooting guidance for VPN access, password standards, phishing reporting, and lost devices.",
    phaseLabel: "Active · Phase 2 (RAG)",
    icon: Laptop,
  },
  {
    id: "employee-info",
    title: "Employee Self-Service",
    description:
      "Authorized lookups for leave balances and employee profile records via PostgreSQL MCP integration.",
    phaseLabel: "Planned · Phase 3 (MCP)",
    icon: UserCheck,
  },
  {
    id: "security-guardrails",
    title: "Governance & Guardrails",
    description:
      "Prompt-injection protection, PII redaction, and voice interaction (STT/TTS).",
    phaseLabel: "Planned · Phase 4",
    icon: ShieldCheck,
  },
];

export function SupportDomainsPanel() {
  return (
    <section
      aria-labelledby="support-domains-heading"
      className="rounded-lg border border-borderToken bg-surface dark:border-slate-800"
    >
      <div className="border-b border-borderToken px-5 py-4 dark:border-slate-800">
        <h2
          id="support-domains-heading"
          className="text-sm font-semibold text-inkPrimary"
        >
          Platform Capabilities &amp; Roadmap
        </h2>
        <p className="mt-1 text-xs text-inkMuted">
          Phase 1 establishes the core API, database, and UI foundation. Domain
          workflows below will be activated in subsequent phases.
        </p>
      </div>

      <ul className="divide-y divide-slate-200 dark:divide-slate-800">
        {SUPPORT_DOMAINS.map((domain) => {
          const Icon = domain.icon;
          return (
            <li key={domain.id} className="flex items-start gap-3.5 px-5 py-4">
              <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-slate-200 bg-subtle text-inkSecondary dark:border-slate-700">
                <Icon className="h-4 w-4" aria-hidden="true" />
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-medium text-inkPrimary">
                    {domain.title}
                  </h3>
                  <span className="rounded border border-slate-200 bg-subtle px-2 py-0.5 text-[11px] font-medium text-inkSecondary dark:border-slate-700">
                    {domain.phaseLabel}
                  </span>
                </div>
                <p className="mt-1 text-xs leading-relaxed text-inkSecondary">
                  {domain.description}
                </p>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
