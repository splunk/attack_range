import {
  ArrowRightLeft,
  ChevronRight,
  Cpu,
  Globe,
  HardDrive,
  KeyRound,
  ListChecks,
  Network,
  Route,
  Server,
  ShieldCheck,
  Waypoints,
} from "lucide-react";
import type { ReactNode } from "react";

import type { TemplateDetail } from "@/api/types";
import { Card } from "@/components/ui/Card";
import { DataTable } from "@/components/ui/DataTable";
import { cn } from "@/lib/cn";
import {
  asRecord,
  readTemplate,
  type Fact,
  type MachineView,
  type NetworkBuildView,
  type NetworkView,
  type OtherDocument,
  type ServerView,
} from "@/lib/templateModel";

/** Instance type or VM size of a machine, if the binding names one. */
export function machineSize(machine: MachineView | undefined): string {
  if (!machine) return "";
  return machine.extras.find((fact) => fact.label === "Instance type" || fact.label === "Size")?.value ?? machine.kind;
}

/** A server document with its provider binding: size, image, interfaces, and provisioning steps. */
export function ServerCard({ server, machine }: { server: ServerView; machine: MachineView | undefined }) {
  const size = machineSize(machine);
  const facts: Fact[] = [
    server.login ? { label: "Login", value: server.login } : null,
    machine?.image ? { label: "Image", value: machine.image } : null,
    machine?.disk ? { label: "Disk", value: machine.disk } : null,
    machine?.publicAddress ? { label: "Public address", value: machine.publicAddress } : null,
    server.bootstrap ? { label: "Startup script", value: server.bootstrap } : null,
    ...(machine?.extras.filter((fact) => fact.label !== "Instance type" && fact.label !== "Size") ?? []),
  ].filter((fact): fact is Fact => fact !== null);

  return (
    <article className="rounded-lg border border-line bg-card">
      <header className="flex flex-wrap items-start gap-3 border-b border-line px-4 py-3">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-line bg-canvas text-primary">
          <Server className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-sm font-medium text-ink">{server.name}</h3>
          <p className="truncate text-xs text-muted">
            {[server.username && `user ${server.username}`, machine?.location].filter(Boolean).join(" · ") || "No binding"}
          </p>
        </div>
        {size ? (
          <span className="inline-flex shrink-0 items-center gap-1 rounded bg-white/5 px-1.5 py-0.5 font-mono text-[11px] text-muted">
            <Cpu className="h-3 w-3" />
            {size}
          </span>
        ) : null}
      </header>

      {facts.length > 0 ? (
        <dl className="grid gap-x-4 gap-y-2 px-4 py-3 text-xs sm:grid-cols-[7rem_minmax(0,1fr)]">
          {facts.map((fact) => (
            <div key={`${fact.label}-${fact.value}`} className="contents">
              <dt className="text-muted">{fact.label}</dt>
              <dd className="min-w-0 break-all text-ink">{fact.value}</dd>
            </div>
          ))}
        </dl>
      ) : null}

      {server.interfaces.length > 0 ? (
        <div className="border-t border-line px-4 py-3">
          <p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">Interfaces</p>
          <ul className="flex flex-col gap-1.5">
            {server.interfaces.map((item) => (
              <li
                key={item.name}
                className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md border border-line bg-canvas px-2.5 py-1.5 text-xs"
              >
                <span className="font-medium text-ink">{item.name}</span>
                <span className="text-muted">on {item.segment}</span>
                {item.address ? <span className="font-mono text-muted">{item.address}</span> : null}
                {item.publicAddress ? (
                  <span className="inline-flex items-center gap-1 rounded bg-amber-400/10 px-1.5 py-0.5 text-[10px] text-amber-300">
                    <Globe className="h-3 w-3" />
                    Public
                  </span>
                ) : null}
                {item.filters.length > 0 ? (
                  <span className="ml-auto inline-flex items-center gap-1 text-muted">
                    <ShieldCheck className="h-3 w-3" />
                    {item.filters.join(", ")}
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {server.steps.length > 0 ? (
        <details className="group border-t border-line">
          <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-3 text-xs font-medium text-muted hover:text-ink">
            <ChevronRight className="h-3.5 w-3.5 transition-transform group-open:rotate-90" />
            <ListChecks className="h-3.5 w-3.5" />
            Provisioning · {server.steps.length} {server.steps.length === 1 ? "step" : "steps"}
          </summary>
          <ol className="flex flex-col gap-2 px-4 pb-4">
            {server.steps.map((step, index) => (
              <li key={`${step.title}-${index}`} className="flex gap-3 rounded-md border border-line bg-canvas p-3">
                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-line text-[10px] font-semibold text-muted">
                  {index + 1}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium text-ink">{step.title}</p>
                  {step.details.length > 0 ? <FactList facts={step.details} /> : null}
                  {Object.keys(step.vars).length > 0 ? (
                    <div className="mt-2">
                      <p className="text-[10px] font-medium uppercase tracking-wide text-muted">Variables</p>
                      <ValueBlock value={step.vars} />
                    </div>
                  ) : null}
                </div>
              </li>
            ))}
          </ol>
        </details>
      ) : null}
    </article>
  );
}

/** Zones, segments, gateways, paths, routes, and filters of one network. */
export function NetworkDetails({ network }: { network: NetworkView }) {
  return (
    <div className="flex flex-col gap-6">
      <section className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-medium">Segments</h2>
          {network.zones.length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {network.zones.map((zone) => (
                <span key={zone.name} className="rounded-full border border-line bg-card px-2.5 py-0.5 text-xs text-ink">
                  {zone.name}
                  <span className="text-muted"> · {zone.exposure}</span>
                </span>
              ))}
            </div>
          ) : null}
        </div>
        <DataTable
          minWidth="36rem"
          rows={network.segments}
          rowKey={(row) => row.name}
          empty="This network has no segments."
          columns={[
            { id: "name", header: "Segment", sortValue: (row) => row.name, cell: (row) => <span className="font-medium">{row.name}</span> },
            { id: "zone", header: "Zone", sortValue: (row) => row.zone, cell: (row) => row.zone },
            { id: "size", header: "Addresses", sortValue: (row) => row.size, cell: (row) => <span className="font-mono text-xs">{row.size}</span> },
            {
              id: "filters",
              header: "Filters",
              cell: (row) =>
                row.filters.length ? (
                  <div className="flex flex-wrap gap-1">
                    {row.filters.map((name) => (
                      <span key={name} className="rounded bg-white/5 px-1.5 py-0.5 text-xs text-muted">
                        {name}
                      </span>
                    ))}
                  </div>
                ) : (
                  <span className="text-muted">None</span>
                ),
            },
          ]}
        />
      </section>

      {network.gateways.length > 0 || network.reachability.length > 0 ? (
        <div className="grid gap-4 lg:grid-cols-2">
          {network.gateways.length > 0 ? (
            <Card icon={<Waypoints className="h-4 w-4" />} title="Gateways" bodyClassName="p-0">
              <ul>
                {network.gateways.map((gateway) => (
                  <li key={gateway.name} className="flex items-start gap-3 border-t border-line px-4 py-2.5 first:border-t-0">
                    <span className="mt-0.5 rounded bg-white/5 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-muted">
                      {gateway.type}
                    </span>
                    <div className="min-w-0 text-sm">
                      <p className="font-medium text-ink">{gateway.name}</p>
                      <p className="text-xs text-muted">
                        on {gateway.attach}
                        {gateway.serves.length ? ` · serves ${gateway.serves.join(", ")}` : ""}
                      </p>
                    </div>
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}
          {network.reachability.length > 0 ? (
            <Card icon={<Globe className="h-4 w-4" />} title="Paths to the internet" bodyClassName="p-0">
              <ul>
                {network.reachability.map((entry) => (
                  <li
                    key={`${entry.from}-${entry.via}`}
                    className="flex items-center gap-2 border-t border-line px-4 py-2.5 text-sm first:border-t-0"
                  >
                    <span className="font-medium text-ink">{entry.from}</span>
                    <ArrowRightLeft className="h-3.5 w-3.5 text-muted" />
                    <span className="text-ink">{entry.to}</span>
                    <span className="ml-auto text-xs text-muted">via {entry.via}</span>
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}
        </div>
      ) : null}

      {network.routes.length > 0 ? (
        <section className="flex flex-col gap-3">
          <h2 className="flex items-center gap-2 text-sm font-medium">
            <Route className="h-4 w-4 text-muted" />
            Routes
          </h2>
          <DataTable
            minWidth="32rem"
            rows={network.routes}
            rowKey={(row) => `${row.from}-${row.prefix}-${row.via}`}
            empty="No routes."
            columns={[
              { id: "from", header: "From", sortValue: (row) => row.from, cell: (row) => row.from },
              { id: "prefix", header: "Prefix", sortValue: (row) => row.prefix, cell: (row) => <span className="font-mono text-xs">{row.prefix}</span> },
              { id: "via", header: "Next hop", sortValue: (row) => row.via, cell: (row) => row.via },
            ]}
          />
        </section>
      ) : null}

      {network.filters.length > 0 ? (
        <section className="flex flex-col gap-3">
          <h2 className="flex items-center gap-2 text-sm font-medium">
            <ShieldCheck className="h-4 w-4 text-muted" />
            Filters
          </h2>
          <div className="grid gap-4 xl:grid-cols-2">
            {network.filters.map((filter) => (
              <Card key={filter.name} title={filter.name} description={`${filter.rules.length} rules`} bodyClassName="p-0">
                {filter.rules.length === 0 ? (
                  <p className="px-4 py-4 text-sm text-muted">This filter has no rules.</p>
                ) : (
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="text-[10px] uppercase tracking-wide text-muted">
                        <th className="px-4 py-2 font-medium">Direction</th>
                        <th className="px-2 py-2 font-medium">Protocol</th>
                        <th className="px-2 py-2 font-medium">Ports</th>
                        <th className="px-4 py-2 font-medium">From or to</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filter.rules.map((rule, index) => (
                        <tr key={index} className="border-t border-line">
                          <td className="px-4 py-2">
                            <span
                              className={cn(
                                "rounded px-1.5 py-0.5 text-[10px] font-medium",
                                /in/i.test(rule.direction) ? "bg-sky-400/10 text-sky-300" : "bg-violet-400/10 text-violet-300",
                              )}
                            >
                              {rule.direction}
                            </span>
                          </td>
                          <td className="px-2 py-2 text-ink">{rule.protocol || "any"}</td>
                          <td className="px-2 py-2 font-mono text-ink">{rule.ports || "all"}</td>
                          <td className="break-all px-4 py-2 font-mono text-muted">{rule.peers || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </Card>
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}

/** How a network binding realizes the network on a provider. */
export function BuildCard({ build }: { build: NetworkBuildView }) {
  return (
    <Card
      icon={<Network className="h-4 w-4" />}
      title={build.name}
      description={`Realizes ${build.network} on ${build.provider}${build.location ? ` in ${build.location}` : ""}.`}
    >
      <FactRows facts={[...build.pieces, ...build.extras]} />
      {build.tags.length > 0 ? (
        <div className="mt-4">
          <p className="mb-2 text-[10px] font-medium uppercase tracking-wide text-muted">Tags</p>
          <div className="flex flex-wrap gap-1.5">
            {build.tags.map((tag) => (
              <span key={tag.label} className="rounded border border-line bg-canvas px-1.5 py-0.5 font-mono text-[11px]">
                <span className="text-muted">{tag.label}=</span>
                {tag.value}
              </span>
            ))}
          </div>
        </div>
      ) : null}
    </Card>
  );
}

export function OtherDocumentCard({ document }: { document: OtherDocument }) {
  return (
    <Card icon={<HardDrive className="h-4 w-4" />} title={document.name} description={document.kind}>
      <ValueBlock value={document.spec} />
    </Card>
  );
}

export function PerimeterList({ sources }: { sources: string[] }) {
  return (
    <Card icon={<KeyRound className="h-4 w-4 text-primary" />} title="Perimeter" description="Outside sources allowed into the internet-exposed segments.">
      {sources.length === 0 ? (
        <p className="text-sm text-amber-300">Not restricted. Set sources when you build.</p>
      ) : (
        <div className="flex flex-wrap gap-2">
          {sources.map((source) => (
            <span key={source} className="rounded-md border border-line bg-canvas px-2 py-1 font-mono text-xs">
              {source}
            </span>
          ))}
        </div>
      )}
    </Card>
  );
}

function FactRows({ facts }: { facts: Fact[] }) {
  if (facts.length === 0) return null;
  return (
    <dl className="grid gap-x-4 gap-y-2 text-xs sm:grid-cols-[8rem_minmax(0,1fr)]">
      {facts.map((fact) => (
        <div key={`${fact.label}-${fact.value}`} className="contents">
          <dt className="text-muted">{fact.label}</dt>
          <dd className="min-w-0 break-all text-ink">{fact.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function FactList({ facts }: { facts: Fact[] }) {
  return (
    <dl className="mt-2 grid gap-1.5">
      {facts.map((fact) => (
        <div key={`${fact.label}-${fact.value}`} className="grid gap-1 sm:grid-cols-[8rem_minmax(0,1fr)]">
          <dt className="text-xs text-muted">{fact.label}</dt>
          <dd className="break-all text-xs text-ink">{fact.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/**
 * A spec as label/value rows. The layout follows the width of the card, not of the window:
 * a value sits next to its label when it fits and wraps below it otherwise.
 * A nested object always goes below its label, indented, so deep specs stay readable in narrow cards.
 */
function ValueBlock({ value, nested = false }: { value: unknown; nested?: boolean }) {
  const rows = Object.entries(asRecord(value) ?? {});
  if (rows.length === 0 && !Array.isArray(value)) return null;
  if (Array.isArray(value)) return <ValueList value={value} />;
  return (
    <dl className={cn("flex flex-col", nested ? "mt-1 gap-1 border-l border-line pl-3" : "mt-2 gap-1.5")}>
      {rows.map(([key, item]) => {
        const block = isBlock(item);
        return (
          <div
            key={key}
            className={cn("flex flex-wrap items-baseline gap-x-3 gap-y-0.5", !nested && "border-t border-line pt-1.5")}
          >
            <dt className={cn("text-xs text-muted", block ? "basis-full" : "w-28 shrink-0")}>{words(key)}</dt>
            <dd className={cn("min-w-0 text-xs text-ink", block ? "basis-full" : "min-w-[8rem] flex-1")}>
              <ValueList value={item} />
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

/** Objects and lists of objects get their own lines under the label. */
function isBlock(value: unknown): boolean {
  if (Array.isArray(value)) return value.length > 0 && value.every((item) => asRecord(item));
  const record = asRecord(value);
  return record !== null && Object.keys(record).length > 0;
}

function ValueList({ value }: { value: unknown }): ReactNode {
  if (value == null || value === "") return <span className="text-muted">—</span>;
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return <span className="break-words">{String(value)}</span>;
  }
  if (Array.isArray(value) && value.length === 0) return <span className="text-muted">—</span>;
  if (Array.isArray(value)) {
    const objects = value.map(asRecord);
    if (value.length > 0 && objects.every((item) => item)) {
      const keys = [...new Set(objects.flatMap((item) => Object.keys(item ?? {})))];
      return (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="text-[10px] uppercase tracking-wide text-muted">
                {keys.map((key) => (
                  <th key={key} className="px-2 py-1 font-medium">
                    {words(key)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {objects.map((item, index) => (
                <tr key={index} className="border-t border-line">
                  {keys.map((key) => (
                    <td key={key} className="px-2 py-1.5 align-top">
                      <ValueList value={item?.[key]} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }
    return <span className="break-words">{value.map((item) => (typeof item === "string" ? item : JSON.stringify(item))).join(", ")}</span>;
  }
  const record = asRecord(value);
  if (!record) return null;
  if (Object.keys(record).length === 0) return <span className="text-muted">—</span>;
  return <ValueBlock value={record} nested />;
}

function words(key: string): string {
  return key
    .replace(/_/g, " ")
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/^./, (letter) => letter.toUpperCase());
}

export function templateSummary(detail: TemplateDetail): string {
  const model = readTemplate(detail);
  const network = model.networks[0];
  const where = model.locations.length ? ` in ${model.locations.join(", ")}` : "";
  const guests = model.servers.length === 1 ? "1 server" : `${model.servers.length} servers`;
  const space = network?.cidr ? ` on ${network.cidr}` : "";
  return `${detail.provider} template for ${detail.network}${where}. ${guests}${space}.`;
}
