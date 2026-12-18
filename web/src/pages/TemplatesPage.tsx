import { BookOpen, CalendarDays, MapPin, Network, Plus, Rocket, Search, Server } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { getTemplate, listTemplates } from "@/api/client";
import type { TemplateSummary } from "@/api/types";
import { ProviderBadge, providerLabel, templateSearchText, templateTitle } from "@/components/ranges/TemplatePicker";
import { Button } from "@/components/ui/Button";
import { Notice } from "@/components/ui/Notice";
import { Page } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/StateMessage";
import { useAsync } from "@/hooks/useAsync";
import { cn } from "@/lib/cn";
import { formatDate, referenceLabel, templateHref } from "@/lib/format";
import { readTemplate } from "@/lib/templateModel";

export function TemplatesPage() {
  const templates = useAsync(() => listTemplates(), []);
  const [query, setQuery] = useState("");
  const [provider, setProvider] = useState("");
  const all = useMemo(() => templates.data?.templates ?? [], [templates.data]);
  const providers = useMemo(() => [...new Set(all.map((template) => template.provider))].sort(), [all]);

  const needle = query.trim().toLowerCase();
  const rows = all.filter((template) => {
    if (provider && template.provider !== provider) return false;
    if (!needle) return true;
    return templateSearchText(template).includes(needle);
  });
  const saved = rows.filter((template) => !template.name.includes("/"));
  const shipped = rows.filter((template) => template.name.includes("/"));

  return (
    <Page
      title="Templates"
      description="Blueprints for a range: a network, its servers, and how they are built on a provider."
      actions={
        <Link to="/templates/new">
          <Button variant="secondary">
            <Plus className="h-4 w-4" />
            Save a template
          </Button>
        </Link>
      }
    >
      {templates.error ? (
        <Notice title="Templates are unavailable" tone="error">
          <p>{templates.error}</p>
          <Button className="mt-3" variant="secondary" onClick={templates.reload}>
            Retry
          </Button>
        </Notice>
      ) : null}

      {all.length > 0 ? (
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <label className="flex h-9 flex-1 items-center gap-2 rounded-md border border-line bg-card px-3 focus-within:border-primary">
            <Search className="h-4 w-4 shrink-0 text-muted" />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search by name, description, or network"
              aria-label="Search templates"
              className="min-w-0 flex-1 bg-transparent text-sm text-ink placeholder:text-muted focus:outline-none"
            />
          </label>
          {providers.length > 1 ? (
            <div role="group" aria-label="Filter by provider" className="flex gap-1 rounded-md border border-line bg-card p-0.5">
              {["", ...providers].map((item) => (
                <button
                  key={item || "all"}
                  type="button"
                  aria-pressed={provider === item}
                  onClick={() => setProvider(item)}
                  className={cn(
                    "h-7 rounded px-3 text-xs font-medium",
                    provider === item ? "bg-white/10 text-ink" : "text-muted hover:text-ink",
                  )}
                >
                  {item ? providerLabel(item) : "All"}
                  <span className="ml-1.5 text-muted">
                    {item ? all.filter((template) => template.provider === item).length : all.length}
                  </span>
                </button>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      {templates.loading && !templates.data ? (
        <Grid>
          {Array.from({ length: 6 }, (_, index) => (
            <div key={index} className="h-48 animate-pulse rounded-lg border border-line bg-card" />
          ))}
        </Grid>
      ) : null}

      {templates.data && all.length === 0 ? (
        <EmptyState
          title="No templates"
          action={
            <Link to="/templates/new">
              <Button>Save a template</Button>
            </Link>
          }
        >
          Save a range config, or install the templates shipped with Attack Range.
        </EmptyState>
      ) : null}

      {all.length > 0 && rows.length === 0 ? (
        <p className="rounded-lg border border-dashed border-line px-4 py-10 text-center text-sm text-muted">
          No template matches “{query}”.
        </p>
      ) : null}

      {saved.length > 0 ? (
        <Group title="Saved on this machine" count={saved.length}>
          {saved.map((template) => (
            <TemplateCard key={template.name} template={template} />
          ))}
        </Group>
      ) : null}
      {shipped.length > 0 ? (
        <Group title="Shipped with Attack Range" count={shipped.length}>
          {shipped.map((template) => (
            <TemplateCard key={template.name} template={template} />
          ))}
        </Group>
      ) : null}
    </Page>
  );
}

function Group({ title, count, children }: { title: string; count: number; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h2 className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-muted">
        {title}
        <span className="rounded-full bg-white/5 px-1.5 text-[11px] normal-case tracking-normal">{count}</span>
      </h2>
      <Grid>{children}</Grid>
    </section>
  );
}

function Grid({ children }: { children: React.ReactNode }) {
  return <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">{children}</div>;
}

/** One template, with the servers and network read from its documents. */
function TemplateCard({ template }: { template: TemplateSummary }) {
  const detail = useAsync(() => getTemplate(template.name), [template.name]);
  const model = useMemo(() => (detail.data ? readTemplate(detail.data) : null), [detail.data]);
  const network = model?.networks[0];
  const servers = model?.servers ?? [];
  const shownServers = servers.slice(0, 4);

  return (
    <article className="group relative flex flex-col rounded-lg border border-line bg-card hover:border-white/20">
      <div className="flex flex-1 flex-col gap-3 p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="text-sm font-medium text-ink">
              <Link
                to={templateHref(template.name)}
                className="after:absolute after:inset-0 after:rounded-lg group-hover:text-primary"
              >
                {templateTitle(template)}
              </Link>
            </h3>
            <p className="mt-0.5 truncate font-mono text-[11px] text-muted">{template.name}</p>
          </div>
          <ProviderBadge provider={template.provider} />
        </div>

        {template.info?.description ? (
          <p className="line-clamp-3 text-xs leading-relaxed text-muted">{template.info.description}</p>
        ) : null}

        {template.info?.references?.length ? (
          <ul className="flex flex-wrap gap-1.5" aria-label="References">
            {template.info.references.map((link) => (
              <li key={link}>
                <a
                  href={link}
                  target="_blank"
                  rel="noopener noreferrer"
                  title={link}
                  className="relative z-10 inline-flex max-w-full items-center gap-1 rounded-md border border-line bg-canvas px-2 py-0.5 text-xs text-muted hover:border-primary/50 hover:text-primary"
                >
                  <BookOpen className="h-3 w-3 shrink-0" />
                  <span className="truncate">{referenceLabel(link).host}</span>
                </a>
              </li>
            ))}
          </ul>
        ) : null}

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
          <span className="inline-flex items-center gap-1.5">
            <Network className="h-3.5 w-3.5" />
            {network ? (
              <>
                {network.name} <span className="font-mono">{network.cidr}</span>
              </>
            ) : (
              template.network
            )}
          </span>
          {model?.locations.length ? (
            <span className="inline-flex items-center gap-1.5">
              <MapPin className="h-3.5 w-3.5" />
              {model.locations.join(", ")}
            </span>
          ) : null}
          {template.info?.date ? (
            <span className="inline-flex items-center gap-1.5" title="Template date">
              <CalendarDays className="h-3.5 w-3.5" />
              {formatDate(template.info.date)}
            </span>
          ) : null}
        </div>

        <div className="mt-auto">
          {detail.loading && !model ? (
            <div className="flex gap-1.5">
              {[0, 1].map((index) => (
                <span key={index} className="h-6 w-20 animate-pulse rounded-md bg-white/5" />
              ))}
            </div>
          ) : servers.length === 0 ? (
            <p className="text-xs text-muted">{detail.error ? "Could not read the template." : "Network only, no servers."}</p>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {shownServers.map((server) => (
                <span
                  key={server.name}
                  className="inline-flex items-center gap-1 rounded-md border border-line bg-canvas px-2 py-0.5 text-xs text-ink"
                >
                  <Server className="h-3 w-3 text-muted" />
                  {server.name}
                </span>
              ))}
              {servers.length > shownServers.length ? (
                <span className="rounded-md px-1.5 py-0.5 text-xs text-muted">+{servers.length - shownServers.length}</span>
              ) : null}
            </div>
          )}
        </div>
      </div>

      <footer className="flex items-center justify-between gap-2 border-t border-line px-4 py-2.5">
        <span className="text-xs text-muted">
          {model ? `${servers.length} ${servers.length === 1 ? "server" : "servers"} · ${network?.segments.length ?? 0} segments` : " "}
        </span>
        <Link
          to={`/ranges/new?template=${encodeURIComponent(template.name)}`}
          className="relative z-10 inline-flex h-7 items-center gap-1.5 rounded-md bg-primary px-2.5 text-xs font-medium text-[#04140C] hover:bg-[#14B87A]"
        >
          <Rocket className="h-3.5 w-3.5" />
          Build
        </Link>
      </footer>
    </article>
  );
}
