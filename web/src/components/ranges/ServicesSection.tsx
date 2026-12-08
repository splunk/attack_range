import { Cloud, ExternalLink, Eye, EyeOff, Globe, Monitor, TerminalSquare } from "lucide-react";
import { useState } from "react";

import type { ManagedServiceView, ServerView, ServiceView } from "@/api/types";
import { CopyButton, CopyText } from "@/components/ui/CopyButton";
import { cn } from "@/lib/cn";

type Row = ServiceView & { server: string };

const SCHEME_ICON = {
  http: Globe,
  https: Globe,
  ssh: TerminalSquare,
  rdp: Monitor,
} as const;

export function serviceRows(servers: ServerView[]): Row[] {
  return servers.flatMap((server) => (server.services ?? []).map((service) => ({ ...service, server: server.name })));
}

export function ServicesSection({
  servers,
  managed = [],
}: {
  servers: ServerView[];
  managed?: ManagedServiceView[];
}) {
  const rows = serviceRows(servers);
  if (rows.length === 0 && managed.length === 0) return null;

  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-medium">Services</h2>
        <p className="text-xs text-muted">Private addresses work only while the range VPN is connected.</p>
      </div>
      <ul className="grid gap-3 sm:grid-cols-2">
        {managed.map((service) => (
          <ManagedServiceCard key={`managed/${service.name}`} service={service} />
        ))}
        {rows.map((row) => (
          <ServiceCard key={`${row.server}/${row.name}`} service={row} />
        ))}
      </ul>
    </section>
  );
}

function ServiceCard({ service }: { service: Row }) {
  const Icon = SCHEME_ICON[service.scheme] ?? Globe;
  const hasCredentials = Boolean(service.username || service.password);
  return (
    <li className="flex flex-col rounded-lg border border-line bg-card">
      <div className="flex items-start gap-3 p-4">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-line bg-canvas text-primary">
          <Icon className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <h3 className="truncate text-sm font-medium text-ink">{service.name}</h3>
            <span className="shrink-0 rounded bg-white/5 px-1.5 py-0.5 font-mono text-[11px] uppercase text-muted">
              {service.scheme}:{service.port}
            </span>
          </div>
          <p className="truncate text-xs text-muted">on {service.server}</p>
          <div className="mt-2">
            <ServiceUrl service={service} />
          </div>
        </div>
      </div>
      {hasCredentials ? (
        <dl className="mt-auto grid grid-cols-[5.5rem_minmax(0,1fr)] items-center gap-x-2 gap-y-1.5 border-t border-line px-4 py-3 text-xs">
          {service.username ? (
            <>
              <dt className="text-muted">Username</dt>
              <dd className="min-w-0">
                <CopyText value={service.username} label="username" />
              </dd>
            </>
          ) : null}
          {service.password ? (
            <>
              <dt className="text-muted">Password</dt>
              <dd className="min-w-0">
                <Secret value={service.password} />
              </dd>
            </>
          ) : null}
        </dl>
      ) : null}
    </li>
  );
}

function ManagedServiceCard({ service }: { service: ManagedServiceView }) {
  return (
    <li className="flex flex-col rounded-lg border border-line bg-card">
      <div className="flex items-start gap-3 p-4">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-line bg-canvas text-primary">
          <Cloud className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <h3 className="truncate text-sm font-medium text-ink">{service.name}</h3>
            <span className="shrink-0 rounded bg-white/5 px-1.5 py-0.5 font-mono text-[11px] uppercase text-muted">
              {service.type}
            </span>
          </div>
          <p className="truncate text-xs text-muted">
            {service.provider} {service.realize} · {service.location}
          </p>
          <div className="mt-2">
            {service.url ? (
              <ExternalUrl url={service.url} />
            ) : (
              <span className="text-xs text-muted">Address available after build</span>
            )}
          </div>
        </div>
      </div>
    </li>
  );
}

function ExternalUrl({ url }: { url: string }) {
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex max-w-full items-center gap-1 font-mono text-xs text-primary hover:underline"
      title={url}
    >
      <span className="truncate">{url}</span>
      <ExternalLink className="h-3 w-3 shrink-0" />
    </a>
  );
}

function ServiceUrl({ service }: { service: ServiceView }) {
  if (!service.url) return <span className="text-xs text-muted">Address available after build</span>;
  if (service.scheme === "http" || service.scheme === "https") return <ExternalUrl url={service.url} />;
  return <CopyText value={service.url} label="address" />;
}

function Secret({ value }: { value: string }) {
  const [shown, setShown] = useState(false);
  const Icon = shown ? EyeOff : Eye;
  return (
    <span className="inline-flex min-w-0 items-center gap-1">
      <span className={cn("truncate font-mono text-xs text-ink", !shown && "tracking-widest")}>
        {shown ? value : "••••••••"}
      </span>
      <button
        type="button"
        aria-label={shown ? "Hide password" : "Show password"}
        title={shown ? "Hide password" : "Show password"}
        onClick={() => setShown((current) => !current)}
        className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-muted hover:bg-white/5 hover:text-ink"
      >
        <Icon className="h-3.5 w-3.5" />
      </button>
      <CopyButton value={value} label="password" />
    </span>
  );
}
