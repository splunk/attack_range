import { Check, Search } from "lucide-react";
import { useMemo, useState } from "react";

import type { TemplateSummary } from "@/api/types";
import { cn } from "@/lib/cn";

const PROVIDER_LABEL: Record<string, string> = { aws: "AWS", azure: "Azure", gcp: "GCP" };

const PROVIDER_TONE: Record<string, string> = {
  aws: "border-amber-400/30 bg-amber-400/10 text-amber-300",
  azure: "border-sky-400/30 bg-sky-400/10 text-sky-300",
  gcp: "border-rose-400/30 bg-rose-400/10 text-rose-300",
};

export function providerLabel(provider: string): string {
  return PROVIDER_LABEL[provider] ?? provider;
}

export function ProviderBadge({ provider, className }: { provider: string; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide",
        PROVIDER_TONE[provider] ?? "border-line bg-white/5 text-muted",
        className,
      )}
    >
      {providerLabel(provider)}
    </span>
  );
}

/** The name in template.yaml, else "aws/ar_aws_splunk_windows_domain" → "Splunk windows domain". */
export function templateTitle(template: TemplateSummary): string {
  if (template.info?.name) return template.info.name;
  let base = template.name.split("/").pop() ?? template.name;
  base = base.replace(/^ar[_-]/i, "").replace(new RegExp(`^${template.provider}[_-]`, "i"), "");
  const words = base.replace(/[_-]+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : template.name;
}

/** The text a template search matches against. */
export function templateSearchText(template: TemplateSummary): string {
  return `${template.name} ${templateTitle(template)} ${template.network} ${template.info?.description ?? ""}`.toLowerCase();
}

/** Choose one stored template from cards, with a text filter and provider filter. */
export function TemplatePicker({
  templates,
  value,
  onChange,
}: {
  templates: TemplateSummary[];
  value: string;
  onChange: (name: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [provider, setProvider] = useState("");
  const providers = useMemo(() => [...new Set(templates.map((template) => template.provider))].sort(), [templates]);

  const needle = query.trim().toLowerCase();
  const shown = templates.filter((template) => {
    if (provider && template.provider !== provider) return false;
    if (!needle) return true;
    return templateSearchText(template).includes(needle);
  });

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <label className="flex h-9 flex-1 items-center gap-2 rounded-md border border-line bg-canvas px-3 focus-within:border-primary">
          <Search className="h-4 w-4 shrink-0 text-muted" />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search templates"
            aria-label="Search templates"
            className="min-w-0 flex-1 bg-transparent text-sm text-ink placeholder:text-muted focus:outline-none"
          />
        </label>
        {providers.length > 1 ? (
          <div role="group" aria-label="Filter by provider" className="flex gap-1 rounded-md border border-line bg-canvas p-0.5">
            {["", ...providers].map((item) => (
              <button
                key={item || "all"}
                type="button"
                aria-pressed={provider === item}
                onClick={() => setProvider(item)}
                className={cn(
                  "h-7 rounded px-2.5 text-xs font-medium",
                  provider === item ? "bg-white/10 text-ink" : "text-muted hover:text-ink",
                )}
              >
                {item ? providerLabel(item) : "All"}
              </button>
            ))}
          </div>
        ) : null}
      </div>

      <div role="radiogroup" aria-label="Template" className="grid gap-2 sm:grid-cols-2">
        {shown.map((template) => {
          const active = template.name === value;
          const shipped = template.name.includes("/");
          return (
            <button
              key={template.name}
              type="button"
              role="radio"
              aria-checked={active}
              onClick={() => onChange(template.name)}
              className={cn(
                "group relative flex flex-col gap-2 rounded-lg border p-3 text-left",
                active
                  ? "border-primary bg-primary/[0.07]"
                  : "border-line bg-canvas hover:border-white/20 hover:bg-white/[0.02]",
              )}
            >
              <div className="flex items-start justify-between gap-2">
                <span className="text-sm font-medium text-ink">{templateTitle(template)}</span>
                <span
                  className={cn(
                    "flex h-4 w-4 shrink-0 items-center justify-center rounded-full border",
                    active ? "border-primary bg-primary text-[#04140C]" : "border-line",
                  )}
                >
                  {active ? <Check className="h-3 w-3" strokeWidth={3} /> : null}
                </span>
              </div>
              {template.info?.description ? (
                <p className="line-clamp-2 text-xs text-muted">{template.info.description}</p>
              ) : null}
              <div className="flex flex-wrap items-center gap-1.5">
                <ProviderBadge provider={template.provider} />
                <span className="rounded bg-white/5 px-1.5 py-0.5 text-[10px] text-muted">
                  {shipped ? "Shipped" : "Saved"}
                </span>
                <span className="truncate font-mono text-[11px] text-muted">{template.name}</span>
              </div>
            </button>
          );
        })}
        {shown.length === 0 ? (
          <p className="col-span-full rounded-lg border border-dashed border-line px-4 py-6 text-center text-sm text-muted">
            No template matches.
          </p>
        ) : null}
      </div>
    </div>
  );
}
