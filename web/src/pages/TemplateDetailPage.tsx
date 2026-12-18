import {
  BookOpen,
  CalendarDays,
  Copy,
  ExternalLink,
  FileCode2,
  MapPin,
  Network,
  Rocket,
  Server,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";

import { getTemplate } from "@/api/client";
import { ConfigBrowser } from "@/components/ranges/ConfigBrowser";
import { ProviderBadge, templateTitle } from "@/components/ranges/TemplatePicker";
import {
  BuildCard,
  NetworkDetails,
  OtherDocumentCard,
  PerimeterList,
  ServerCard,
  machineSize,
} from "@/components/templates/TemplateConfiguration";
import { TemplateDiagram } from "@/components/templates/TemplateDiagram";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { CopyText } from "@/components/ui/CopyButton";
import { Notice } from "@/components/ui/Notice";
import { Page } from "@/components/ui/Page";
import { Stat } from "@/components/ui/Stat";
import { EmptyState } from "@/components/ui/StateMessage";
import { Tab, TabCount, TabList, TabPanel, Tabs } from "@/components/ui/Tabs";
import { useAsync } from "@/hooks/useAsync";
import { formatDate, referenceLabel } from "@/lib/format";
import { ANYWHERE } from "@/lib/perimeter";
import { machineFor, readTemplate, type TemplateModel } from "@/lib/templateModel";
import { templateFiles } from "@/lib/templateFiles";

export function TemplateDetailPage() {
  const name = useParams()["*"] ?? "";
  const template = useAsync(() => getTemplate(name), [name]);
  const [tab, setTab] = useState("overview");
  const detail = template.data;
  const model = useMemo(() => (detail ? readTemplate(detail) : null), [detail]);
  const files = useMemo(() => (detail ? templateFiles(detail) : null), [detail]);

  if (!name || name === "new") return <Navigate to="/templates" replace />;
  if (template.loading && !detail) return <DetailSkeleton />;
  if (!detail || !model || !files) {
    return (
      <Page title="Template" back={{ to: "/templates", label: "Templates" }}>
        <Notice title="Template is unavailable" tone="error">
          {template.error || "This template was not found."}
        </Notice>
      </Page>
    );
  }

  const network = model.networks[0];
  const shipped = detail.name.includes("/");
  const buildHref = `/ranges/new?template=${encodeURIComponent(detail.name)}`;

  return (
    <Page
      title={templateTitle(detail)}
      back={{ to: "/templates", label: "Templates" }}
      badge={
        <span className="inline-flex items-center gap-1.5">
          <ProviderBadge provider={detail.provider} />
          <span className="rounded bg-white/5 px-1.5 py-0.5 text-[10px] text-muted">{shipped ? "Shipped" : "Saved"}</span>
        </span>
      }
      meta={
        <div className="flex flex-col gap-2">
          {detail.info?.description ? (
            <p className="max-w-3xl text-sm leading-6 text-muted">{detail.info.description}</p>
          ) : null}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-muted">
            <CopyText value={detail.name} label="template name" className="[&>span:first-child]:text-muted" />
            <span className="inline-flex items-center gap-1.5">
              <Network className="h-3.5 w-3.5" />
              {detail.network}
            </span>
            {model.locations.length ? (
              <span className="inline-flex items-center gap-1.5">
                <MapPin className="h-3.5 w-3.5" />
                {model.locations.join(", ")}
              </span>
            ) : null}
            {detail.info ? (
              <>
                <span className="inline-flex items-center gap-1.5" title="Template date">
                  <CalendarDays className="h-3.5 w-3.5" />
                  {formatDate(detail.info.date)}
                </span>
                <CopyText value={detail.info.id} label="template id" className="[&>span:first-child]:text-muted" />
              </>
            ) : null}
          </div>
        </div>
      }
      actions={
        <div className="flex items-center gap-2">
          <Link to={`/templates/new?from=${encodeURIComponent(detail.name)}`}>
            <Button variant="secondary">
              <Copy className="h-4 w-4" />
              Copy to new template
            </Button>
          </Link>
          <Link to={buildHref}>
            <Button>
              <Rocket className="h-4 w-4" />
              Build this template
            </Button>
          </Link>
        </div>
      }
    >
      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat icon={<Server className="h-4 w-4" />} label="Servers" value={model.servers.length} hint={sizes(model)} />
        <Stat
          icon={<Network className="h-4 w-4" />}
          label="Network"
          value={network?.cidr ?? "—"}
          hint={network ? `${network.segments.length} segments` : undefined}
          mono
        />
        <PerimeterStat sources={network?.perimeter ?? []} />
        <Stat
          icon={<FileCode2 className="h-4 w-4" />}
          label="Files"
          value={Object.keys(files).length}
          hint={`${detail.documents.length} documents · ${Object.keys(detail.files).length} scripts`}
        />
      </dl>

      <Tabs value={tab} onValueChange={setTab}>
        <TabList>
          <Tab value="overview">Overview</Tab>
          <Tab value="diagram">Diagram</Tab>
          <Tab value="network">
            Network
            {network ? <TabCount>{network.segments.length}</TabCount> : null}
          </Tab>
          <Tab value="files">
            Files
            <TabCount>{Object.keys(files).length}</TabCount>
          </Tab>
        </TabList>

        <TabPanel value="overview">
          <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
            <section className="flex min-w-0 flex-col gap-3">
              <h2 className="text-sm font-medium">Servers</h2>
              {model.servers.length === 0 ? (
                <EmptyState title="No servers">This template builds only the network.</EmptyState>
              ) : (
                <div className="grid gap-3 2xl:grid-cols-2">
                  {model.servers.map((server) => (
                    <ServerCard key={server.name} server={server} machine={machineFor(server, model.machines)} />
                  ))}
                </div>
              )}
            </section>
            <aside className="flex min-w-0 flex-col gap-4">
              {detail.info?.references?.length ? <ReferenceList links={detail.info.references} /> : null}
              {network ? <PerimeterList sources={network.perimeter} /> : null}
              {network ? (
                <Card
                  icon={<Network className="h-4 w-4" />}
                  title={network.name}
                  description={<span className="font-mono">{network.cidr}</span>}
                  bodyClassName="p-0"
                >
                  <ul>
                    {network.segments.map((segment) => (
                      <li
                        key={segment.name}
                        className="flex items-center justify-between gap-3 border-t border-line px-4 py-2.5 first:border-t-0"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-sm text-ink">{segment.name}</p>
                          <p className="text-xs text-muted">{segment.zone}</p>
                        </div>
                        <span className="shrink-0 font-mono text-xs text-muted">{segment.size}</span>
                      </li>
                    ))}
                  </ul>
                </Card>
              ) : null}
              {model.builds.map((build) => (
                <BuildCard key={build.name} build={build} />
              ))}
              {model.other.map((document) => (
                <OtherDocumentCard key={`${document.kind}-${document.name}`} document={document} />
              ))}
              <Link
                to={buildHref}
                className="group flex items-center gap-3 rounded-lg border border-primary/30 bg-primary/[0.06] px-4 py-3 hover:border-primary/60"
              >
                <Rocket className="h-4 w-4 text-primary" />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium text-ink">Build a range from this</span>
                  <span className="block text-xs text-muted">Name it and adjust the perimeter before it starts.</span>
                </span>
              </Link>
            </aside>
          </div>
        </TabPanel>

        <TabPanel value="diagram">
          {model.networks.length === 0 && model.servers.length === 0 ? (
            <EmptyState title="Nothing to draw">This template has no network and no servers.</EmptyState>
          ) : (
            <TemplateDiagram model={model} title={templateTitle(detail)} />
          )}
        </TabPanel>

        <TabPanel value="network">
          {model.networks.length === 0 ? (
            <EmptyState title="No network">This template has no network document.</EmptyState>
          ) : (
            model.networks.map((item) => (
              <div key={item.name} className="flex flex-col gap-3">
                {model.networks.length > 1 ? (
                  <h2 className="text-sm font-medium">
                    {item.name} <span className="font-mono font-normal text-muted">· {item.cidr}</span>
                  </h2>
                ) : null}
                <NetworkDetails network={item} />
              </div>
            ))
          )}
        </TabPanel>

        <TabPanel value="files">
          <ConfigBrowser files={Object.keys(files)} contents={files} />
          <p className="-mt-3 text-xs text-muted">
            Documents are shown as YAML. Startup scripts under user_data are copied to a guest when its server names them.
          </p>
        </TabPanel>
      </Tabs>
    </Page>
  );
}

/** Reports and articles the template is based on, opened in a new tab. */
function ReferenceList({ links }: { links: string[] }) {
  return (
    <Card icon={<BookOpen className="h-4 w-4" />} title="References" bodyClassName="p-0">
      <ul>
        {links.map((link) => {
          const { host, title } = referenceLabel(link);
          return (
            <li key={link} className="border-t border-line first:border-t-0">
              <a
                href={link}
                target="_blank"
                rel="noopener noreferrer"
                title={link}
                className="group flex items-start gap-3 px-4 py-2.5 hover:bg-white/[0.03]"
              >
                <span className="min-w-0 flex-1">
                  <span className="block text-sm text-ink group-hover:text-primary">{title}</span>
                  <span className="block truncate text-xs text-muted">{host}</span>
                </span>
                <ExternalLink className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted group-hover:text-primary" />
              </a>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

function PerimeterStat({ sources }: { sources: string[] }) {
  const open = sources.length === 0 || sources.includes(ANYWHERE);
  return (
    <Stat
      icon={open ? <ShieldAlert className="h-4 w-4" /> : <ShieldCheck className="h-4 w-4" />}
      tone={open ? "warning" : "ok"}
      label="Perimeter"
      value={open ? "Open" : "Restricted"}
      hint={sources.length === 0 ? "No perimeter set" : `${sources.length} ${sources.length === 1 ? "source" : "sources"}`}
    />
  );
}

/** "t3.xlarge, 2× t3.medium" from the server bindings. */
function sizes(model: TemplateModel): string | undefined {
  const counts = new Map<string, number>();
  for (const server of model.servers) {
    const size = machineSize(machineFor(server, model.machines));
    if (size) counts.set(size, (counts.get(size) ?? 0) + 1);
  }
  if (counts.size === 0) return undefined;
  return [...counts.entries()].map(([size, count]) => (count > 1 ? `${count}× ${size}` : size)).join(", ");
}

/** The template as files: each document as `<name>.<kind>.yaml`, plus startup scripts under user_data/. */
function DetailSkeleton() {
  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-6" aria-label="Loading template">
      <div className="h-4 w-20 animate-pulse rounded bg-white/5" />
      <div className="h-7 w-72 animate-pulse rounded bg-white/5" />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {Array.from({ length: 4 }, (_, index) => (
          <div key={index} className="h-[5.5rem] animate-pulse rounded-lg border border-line bg-card" />
        ))}
      </div>
      <div className="h-64 animate-pulse rounded-lg border border-line bg-card" />
    </div>
  );
}
