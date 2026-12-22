import {
  Activity,
  ArrowRight,
  CircleStop,
  Cloud,
  Download,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Network,
  Pencil,
  RefreshCw,
  Server,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  User,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useParams } from "react-router-dom";

import { continueRange, destroyRange, getRange, listRangeLogs, readRangeLog, stopRange, ApiError } from "@/api/client";
import type { RangeDetail, ServerView } from "@/api/types";
import { LogPanel } from "@/components/logs/LogPanel";
import { PerimeterSection } from "@/components/perimeter/PerimeterSection";
import { AdversarySimulationSection, useSimulations } from "@/components/ranges/AdversarySimulationSection";
import { ServicesSection, serviceRows } from "@/components/ranges/ServicesSection";
import { ConfigBrowser } from "@/components/ranges/ConfigBrowser";
import { ExportSection } from "@/components/ranges/ExportSection";
import { ProvisioningSection } from "@/components/ranges/ProvisioningSection";
import { SharesSection } from "@/components/ranges/SharesSection";
import { UpdateRangeDialog } from "@/components/ranges/UpdateRangeDialog";
import { TemplateDiagram } from "@/components/templates/TemplateDiagram";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { CopyButton, CopyText } from "@/components/ui/CopyButton";
import { DataTable } from "@/components/ui/DataTable";
import { Modal } from "@/components/ui/Modal";
import { Notice } from "@/components/ui/Notice";
import { Page } from "@/components/ui/Page";
import { Stat } from "@/components/ui/Stat";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { Loading, EmptyState } from "@/components/ui/StateMessage";
import { Tab, TabCount, TabList, TabPanel, Tabs } from "@/components/ui/Tabs";
import { useToast } from "@/components/ui/Toaster";
import { Tooltip } from "@/components/ui/Tooltip";
import { cn } from "@/lib/cn";
import { formatRelative, formatWhen } from "@/lib/format";
import { ANYWHERE } from "@/lib/perimeter";
import { chartColor, isPollingState, stateLabel } from "@/lib/states";
import { readTemplate } from "@/lib/templateModel";

type TabId = "overview" | "diagram" | "simulation" | "export" | "provisioning" | "activity" | "configuration";

const DOT_COLOR: Record<string, string> = {
  slate: "bg-slate-400",
  blue: "bg-blue-400",
  amber: "bg-amber-400",
  emerald: "bg-emerald-400",
  rose: "bg-rose-400",
  orange: "bg-orange-400",
  cyan: "bg-cyan-400",
  gray: "bg-gray-500",
};

export function RangeDetailPage() {
  const { rangeId = "" } = useParams();
  const toast = useToast();
  const { range, error, loading, removed, reload } = useRange(rangeId);
  const [pending, setPending] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [confirmDestroy, setConfirmDestroy] = useState(false);
  const [confirmStop, setConfirmStop] = useState(false);
  const [force, setForce] = useState(false);
  const [updateOpen, setUpdateOpen] = useState(false);
  const [followLog, setFollowLog] = useState<string | null>(null);
  const [tab, setTab] = useState<TabId>("overview");
  const listLogs = useCallback(() => listRangeLogs(rangeId), [rangeId]);
  const readLog = useCallback((logId: string, offset: number) => readRangeLog(rangeId, logId, offset), [rangeId]);
  const simulations = useSimulations(rangeId);
  // The range is polled; redraw the diagram only when its documents change.
  const documentsKey = JSON.stringify(range?.documents ?? []);
  const model = useMemo(
    () => readTemplate({ documents: JSON.parse(documentsKey) as Record<string, unknown>[] }),
    [documentsKey],
  );

  /** Show the log of a command that just started. */
  function follow(logId?: string | null) {
    if (!logId) return;
    setFollowLog(logId);
    setTab("activity");
  }

  async function onRefresh() {
    setRefreshing(true);
    try {
      await reload();
    } finally {
      setRefreshing(false);
    }
  }

  async function onContinue() {
    if (!range) return;
    setPending(true);
    setActionError(null);
    try {
      const accepted = await continueRange(range.id, "terraform");
      follow(accepted.log_id);
      toast({ title: "Build continuing", description: stateLabel(accepted.state) });
      await reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not continue the build.");
    } finally {
      setPending(false);
    }
  }

  async function onDestroy() {
    if (!range) return;
    setPending(true);
    setActionError(null);
    try {
      const accepted = await destroyRange(range.id, "terraform", force);
      follow(accepted.log_id);
      toast({ title: "Destroy started", description: `${accepted.name} is ${stateLabel(accepted.state)}.` });
      setConfirmDestroy(false);
      setForce(false);
      await reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not destroy the range.");
    } finally {
      setPending(false);
    }
  }

  async function onStop() {
    if (!range) return;
    setPending(true);
    setActionError(null);
    try {
      const stopped = await stopRange(range.id);
      toast({ title: "Stopped", description: `${stopped.name ?? range.name} is ${stateLabel(stopped.state ?? "")}.` });
      setConfirmStop(false);
      await reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not stop the range.");
      setConfirmStop(false);
    } finally {
      setPending(false);
    }
  }

  if (loading && !range) return <Loading label="Loading range" />;
  if (removed) {
    return (
      <Page title="Range" back={{ to: "/ranges", label: "Ranges" }}>
        <EmptyState title="This range was removed">
          The infrastructure is gone, and the range folder was deleted from this machine.
        </EmptyState>
      </Page>
    );
  }
  if (!range) {
    return (
      <Page title="Range" back={{ to: "/ranges", label: "Ranges" }}>
        <Notice title="Range is unavailable" tone="error">
          {error || "This range was not found."}
        </Notice>
      </Page>
    );
  }

  const canDestroy = range.state !== "destroying" && range.state !== "destroyed";
  const canStop = range.state === "building" || range.state === "wait_for_vpn" || range.state === "destroying";
  const canUpdate = !["building", "simulation", "destroying", "destroyed"].includes(range.state);
  const canShare = range.state === "built" || range.state === "build_failed";
  const canSimulate = canShare || range.state === "simulation";
  const gateway = range.outputs?.wireguard as { public_ip?: string } | undefined;
  const hasGateway = Boolean(gateway?.public_ip) && range.state !== "wait_for_vpn";
  const live = isPollingState(range.state);
  const services = serviceRows(range.servers);
  const managed = range.managed_services ?? [];
  const provisioning = range.provisioning ?? [];
  const provisioningFailed = provisioning.filter((server) =>
    ["failed", "not_started", "interrupted"].includes(server.status),
  ).length;

  return (
    <Page
      title={range.name}
      back={{ to: "/ranges", label: "Ranges" }}
      badge={
        <span className="inline-flex items-center gap-2" aria-live="polite">
          <StatusBadge state={range.state} />
          {live ? <LiveDot /> : null}
        </span>
      }
      meta={
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-muted">
          <CopyText value={range.id} label="range id" className="[&>span:first-child]:text-muted" />
          <MetaItem icon={<Cloud className="h-3.5 w-3.5" />}>{providerLabel(range.provider)}</MetaItem>
          {range.user_name ? <MetaItem icon={<User className="h-3.5 w-3.5" />}>{range.user_name}</MetaItem> : null}
          <Tooltip content={formatWhen(range.updated_at)}>
            <span>Updated {formatRelative(range.updated_at)}</span>
          </Tooltip>
        </div>
      }
      actions={
        <>
          <Button
            variant="ghost"
            aria-label="Refresh"
            title="Refresh"
            disabled={refreshing}
            onClick={() => void onRefresh()}
          >
            <RefreshCw className={cn("h-4 w-4", refreshing && "animate-spin")} />
          </Button>
          {canUpdate ? (
            <Button
              variant="secondary"
              onClick={() => {
                setUpdateOpen(true);
                void reload();
              }}
            >
              <Pencil className="h-4 w-4" />
              Update
            </Button>
          ) : null}
          {canStop ? (
            <Button variant="secondary" onClick={() => setConfirmStop(true)}>
              <CircleStop className="h-4 w-4" />
              Stop
            </Button>
          ) : null}
          {canDestroy ? (
            <Button
              variant="danger"
              onClick={() => {
                setForce(false);
                setConfirmDestroy(true);
              }}
            >
              <Trash2 className="h-4 w-4" />
              Destroy
            </Button>
          ) : null}
        </>
      }
    >
      {error ? (
        <Notice title="Could not refresh" tone="warning">
          {error}
        </Notice>
      ) : null}
      {range.error ? (
        <Notice title="Range error" tone="error">
          {range.error}
        </Notice>
      ) : null}
      {range.documents_error ? (
        <Notice title="Documents" tone="warning">
          {range.documents_error}
        </Notice>
      ) : null}
      {actionError ? (
        <Notice title="Action failed" tone="error">
          {actionError}
        </Notice>
      ) : null}

      {range.state === "wait_for_vpn" ? (
        <VpnStep
          rangeName={range.name}
          config={range.wireguard_config}
          pending={pending}
          onContinue={() => void onContinue()}
        />
      ) : null}

      {live ? (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-blue-400/30 bg-blue-400/[0.06] px-4 py-3">
          <Loader2 className="h-4 w-4 animate-spin text-blue-300" />
          <div className="min-w-0 flex-1">
            <p className="text-sm font-medium text-ink">
              {range.state === "destroying"
                ? "Destroying infrastructure"
                : range.state === "simulation"
                  ? "Running an attack simulation"
                  : "Building the range"}
            </p>
            <p className="text-xs text-muted">This page refreshes every few seconds.</p>
          </div>
          {tab !== "activity" ? (
            <Button size="sm" variant="secondary" onClick={() => setTab("activity")}>
              View live log
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          ) : null}
        </div>
      ) : null}

      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat icon={<Server className="h-4 w-4" />} label="Servers" value={range.servers.length} />
        <Stat icon={<KeyRound className="h-4 w-4" />} label="Services" value={services.length + managed.length} />
        <Stat
          icon={<Network className="h-4 w-4" />}
          label="Network"
          value={range.network?.cidr ?? "—"}
          hint={range.network ? `${range.network.segments.length} segments` : undefined}
          mono
        />
        <PerimeterStat perimeter={range.network ? range.network.perimeter : undefined} />
      </dl>

      <Tabs value={tab} onValueChange={(value) => setTab(value as TabId)}>
        <TabList>
          <Tab value="overview">Overview</Tab>
          <Tab value="diagram">Diagram</Tab>
          <Tab value="simulation">
            Adversary Simulation
            {simulations.running > 0 ? (
              <LiveDot />
            ) : simulations.simulations && simulations.simulations.length > 0 ? (
              <TabCount>{simulations.simulations.length}</TabCount>
            ) : null}
          </Tab>
          <Tab value="export">Export</Tab>
          {provisioning.length > 0 ? (
            <Tab value="provisioning">
              Provisioning
              {provisioningFailed > 0 ? (
                <span className="ml-1.5 rounded-full bg-rose-400/15 px-1.5 text-xs text-rose-200">{provisioningFailed}</span>
              ) : (
                <TabCount>{provisioning.length}</TabCount>
              )}
            </Tab>
          ) : null}
          <Tab value="activity">
            Activity
            {live ? <LiveDot /> : range.history.length > 0 ? <TabCount>{range.history.length}</TabCount> : null}
          </Tab>
          <Tab value="configuration">
            Configuration
            {range.files.length > 0 ? <TabCount>{range.files.length}</TabCount> : null}
          </Tab>
        </TabList>

        <TabPanel value="overview">
          <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
            <div className="flex min-w-0 flex-col gap-6">
              {services.length + managed.length > 0 ? (
                <ServicesSection servers={range.servers} managed={managed} />
              ) : (
                <EmptyState title="No services yet">
                  {range.state === "built"
                    ? "The template declares no services for these servers."
                    : "Service links and credentials appear here once the range is built."}
                </EmptyState>
              )}
              <ServersTable servers={range.servers} />
            </div>
            <aside className="flex min-w-0 flex-col gap-4">
              <DetailsCard range={range} />
              {range.network ? (
                <PerimeterSection
                  rangeId={range.id}
                  network={range.network.name}
                  perimeter={range.network.perimeter}
                  canUpdate={canUpdate}
                  onUpdated={(logId) => {
                    follow(logId);
                    void reload();
                  }}
                />
              ) : null}
              <NetworkCard range={range} />
              {hasGateway && range.wireguard_config ? (
                <WireGuardCard rangeName={range.name} config={range.wireguard_config} />
              ) : null}
              {hasGateway && range.shares !== undefined ? (
                <SharesSection
                  rangeId={range.id}
                  rangeName={range.name}
                  shares={range.shares}
                  canShare={canShare}
                  onStarted={(logId) => {
                    follow(logId);
                    void reload();
                  }}
                />
              ) : null}
            </aside>
          </div>
        </TabPanel>

        <TabPanel value="simulation" keepMounted>
          <AdversarySimulationSection
            rangeId={range.id}
            servers={range.servers}
            simulations={simulations.simulations}
            listError={simulations.error}
            canRun={canSimulate}
            needsVpn={hasGateway}
            onReload={async () => {
              await Promise.all([simulations.reload(), reload()]);
            }}
            onViewLog={follow}
          />
        </TabPanel>

        <TabPanel value="export" keepMounted>
          <ExportSection
            rangeId={range.id}
            rangeName={range.name}
            servers={range.servers}
            canExport={canSimulate}
            needsVpn={hasGateway}
          />
        </TabPanel>

        <TabPanel value="provisioning">
          <ProvisioningSection
            rangeId={range.id}
            servers={provisioning}
            error={range.provisioning_error}
            canProvision={canShare}
            needsVpn={hasGateway}
            onStarted={(logId) => {
              // Stay on this tab so the statuses change while the run goes on.
              if (logId) setFollowLog(logId);
              void reload();
            }}
          />
        </TabPanel>

        <TabPanel value="activity">
          <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
            <div className="min-w-0">
              <LogPanel
                list={listLogs}
                read={readLog}
                selectId={followLog}
                refreshKey={`${range.state}-${followLog ?? ""}`}
                onFinished={() => void reload()}
                empty="No build, update, share, destroy, or simulation has written a log for this range yet."
              />
            </div>
            <HistoryCard history={range.history} />
          </div>
        </TabPanel>

        <TabPanel value="diagram">
          {model.networks.length === 0 && model.servers.length === 0 ? (
            <EmptyState title="Nothing to draw">
              {range.documents_error ?? "The range's config files have no network and no servers."}
            </EmptyState>
          ) : (
            <TemplateDiagram model={model} title={range.name} />
          )}
        </TabPanel>

        <TabPanel value="configuration">
          <ConfigBrowser files={range.files} contents={range.file_contents ?? {}} onReload={reload} />
        </TabPanel>
      </Tabs>

      <Modal
        open={confirmDestroy}
        onOpenChange={setConfirmDestroy}
        title={`Destroy ${range.name}?`}
        description="This removes the range infrastructure from the provider. A successful destroy also deletes the range folder on this machine."
      >
        {range.state === "building" ? (
          <label className="flex items-start gap-2 rounded-md border border-amber-400/30 bg-amber-400/[0.06] p-3 text-sm text-ink">
            <input type="checkbox" className="mt-0.5" checked={force} onChange={(event) => setForce(event.target.checked)} />
            <span>Force stop the build, then destroy. A range that is still building cannot be destroyed without this.</span>
          </label>
        ) : (
          <p className="text-sm text-muted">The range moves to destroying, then destroyed or destroy failed.</p>
        )}
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmDestroy(false)}>
            Cancel
          </Button>
          <Button variant="danger" disabled={pending || (range.state === "building" && !force)} onClick={() => void onDestroy()}>
            <Trash2 className="h-4 w-4" />
            {pending ? "Working…" : "Destroy range"}
          </Button>
        </div>
      </Modal>

      <Modal
        open={confirmStop}
        onOpenChange={setConfirmStop}
        title={`Stop ${range.name}?`}
        description="The running terraform, ansible, and ssh processes are stopped, and no retry or next step starts."
      >
        <p className="text-sm text-muted">
          {range.state === "destroying"
            ? "The range becomes destroy failed. Whatever was not removed yet stays until you destroy the range again."
            : "The range becomes build failed. The infrastructure created so far stays. Update the range to provision it again, or destroy it."}
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmStop(false)}>
            Cancel
          </Button>
          <Button variant="danger" disabled={pending} onClick={() => void onStop()}>
            <CircleStop className="h-4 w-4" />
            {pending ? "Working…" : "Stop"}
          </Button>
        </div>
      </Modal>

      <UpdateRangeDialog
        open={updateOpen}
        onOpenChange={setUpdateOpen}
        rangeId={range.id}
        files={range.files}
        contents={range.file_contents ?? {}}
        onReload={reload}
        onUpdated={(logId) => {
          follow(logId);
          void reload();
        }}
      />
    </Page>
  );
}

function providerLabel(provider: string): string {
  const known: Record<string, string> = { aws: "AWS", azure: "Azure", gcp: "GCP" };
  return known[provider] ?? provider;
}

function LiveDot() {
  return (
    <span className="relative inline-flex h-2 w-2" aria-label="Live">
      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-blue-400 opacity-60" />
      <span className="relative inline-flex h-2 w-2 rounded-full bg-blue-400" />
    </span>
  );
}

function MetaItem({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      {icon}
      {children}
    </span>
  );
}

function PerimeterStat({ perimeter }: { perimeter: string[] | null | undefined }) {
  if (perimeter === undefined) {
    return <Stat icon={<ShieldCheck className="h-4 w-4" />} label="Perimeter" value="—" />;
  }
  const open = perimeter === null || perimeter.includes(ANYWHERE);
  return (
    <Stat
      icon={open ? <ShieldAlert className="h-4 w-4" /> : <ShieldCheck className="h-4 w-4" />}
      tone={open ? "warning" : "ok"}
      label="Perimeter"
      value={open ? "Open" : "Restricted"}
      hint={
        perimeter === null
          ? "No perimeter set"
          : `${perimeter.length} ${perimeter.length === 1 ? "source" : "sources"} allowed`
      }
    />
  );
}

function DetailsCard({ range }: { range: RangeDetail }) {
  const rows: [string, ReactNode][] = [
    ["Provider", providerLabel(range.provider)],
    ["User", range.user_name || "—"],
    ["State file", range.local_state ? "Local" : "Remote"],
    ["Created", formatWhen(range.created_at)],
    ["Updated", formatWhen(range.updated_at)],
    ["Location", <CopyText key="location" value={range.location} label="location" />],
    ["Source", <CopyText key="source" value={range.source} label="source" />],
  ];
  return (
    <Card title="Details">
      <dl className="grid grid-cols-[5.5rem_minmax(0,1fr)] gap-x-3 gap-y-2.5 text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-xs leading-5 text-muted">{label}</dt>
            <dd className="min-w-0 truncate text-xs leading-5 text-ink">{value}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

function NetworkCard({ range }: { range: RangeDetail }) {
  const network = range.network;
  return (
    <Card
      icon={<Network className="h-4 w-4" />}
      title={network ? network.name : "Network"}
      description={network ? <span className="font-mono">{network.cidr}</span> : "No network is recorded for this range."}
      bodyClassName="p-0"
    >
      {network && network.segments.length > 0 ? (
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
              <span className="shrink-0 font-mono text-xs text-muted">{segment.cidr}</span>
            </li>
          ))}
        </ul>
      ) : undefined}
    </Card>
  );
}

function ServersTable({ servers }: { servers: ServerView[] }) {
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-sm font-medium">Servers</h2>
      <DataTable
        minWidth="36rem"
        rows={servers}
        rowKey={(row) => row.name}
        empty="No servers are recorded for this range."
        columns={[
          {
            id: "name",
            header: "Name",
            sortValue: (row) => row.name,
            cell: (row) => (
              <div className="flex items-center gap-2.5">
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-line bg-canvas text-muted">
                  <Server className="h-3.5 w-3.5" />
                </span>
                <div className="min-w-0">
                  <p className="truncate font-medium">{row.name}</p>
                  <p className="truncate text-xs text-muted">{row.username}</p>
                </div>
              </div>
            ),
          },
          {
            id: "private",
            header: "Private IP",
            sortValue: (row) => row.private_ip ?? "",
            cell: (row) => (row.private_ip ? <CopyText value={row.private_ip} label="private IP" /> : <Dash />),
          },
          {
            id: "public",
            header: "Public IP",
            sortValue: (row) => row.public_ip ?? "",
            cell: (row) => (row.public_ip ? <CopyText value={row.public_ip} label="public IP" /> : <Dash />),
          },
          {
            id: "interfaces",
            header: "Segments",
            cell: (row) =>
              row.interfaces.length === 0 ? (
                <Dash />
              ) : (
                <div className="flex flex-wrap gap-1">
                  {row.interfaces.map((name) => (
                    <span key={name} className="rounded bg-white/5 px-1.5 py-0.5 text-xs text-muted">
                      {name}
                    </span>
                  ))}
                </div>
              ),
          },
        ]}
      />
    </section>
  );
}

function Dash() {
  return <span className="text-muted">—</span>;
}

function HistoryCard({ history }: { history: RangeDetail["history"] }) {
  const entries = [...history].reverse();
  return (
    <Card icon={<Activity className="h-4 w-4" />} title="State history">
      {entries.length === 0 ? (
        <p className="text-sm text-muted">No state history.</p>
      ) : (
        <ol className="relative flex flex-col gap-4">
          <span aria-hidden="true" className="absolute bottom-1.5 left-[4.5px] top-1.5 w-px bg-line" />
          {entries.map((entry, index) => (
            <li key={`${entry.at}-${entry.state}-${index}`} className="relative flex gap-3">
              <span
                aria-hidden="true"
                className={cn(
                  "relative mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ring-4 ring-card",
                  DOT_COLOR[chartColor(entry.state)],
                )}
              />
              <div className="min-w-0">
                <div className="flex flex-wrap items-baseline gap-x-2">
                  <span className="text-sm font-medium capitalize text-ink">{stateLabel(entry.state)}</span>
                  <Tooltip content={formatWhen(entry.at)}>
                    <span className="text-xs text-muted">{formatRelative(entry.at)}</span>
                  </Tooltip>
                </div>
                {entry.message ? <p className="mt-0.5 break-words text-xs leading-5 text-muted">{entry.message}</p> : null}
              </div>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

function downloadConfig(rangeName: string, config: string) {
  const blob = new Blob([config], { type: "text/plain" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${rangeName.replace(/[^\w.-]+/g, "_") || "range"}.conf`;
  link.click();
  URL.revokeObjectURL(url);
}

function WireGuardConfig({ rangeName, config, defaultShown }: { rangeName: string; config: string; defaultShown: boolean }) {
  const [shown, setShown] = useState(defaultShown);
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-2">
        <CopyButton value={config} label="WireGuard configuration" showLabel />
        <Button size="sm" variant="secondary" onClick={() => downloadConfig(rangeName, config)}>
          <Download className="h-3.5 w-3.5" />
          Download .conf
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setShown((current) => !current)}>
          {shown ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
          {shown ? "Hide" : "Show"}
        </Button>
      </div>
      {shown ? (
        <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-md border border-line bg-canvas p-3 font-mono text-xs leading-5 text-ink">
          {config}
        </pre>
      ) : null}
    </div>
  );
}

function WireGuardCard({ rangeName, config }: { rangeName: string; config: string }) {
  return (
    <Card
      icon={<KeyRound className="h-4 w-4" />}
      title="WireGuard VPN"
      description="Connect to reach private service addresses."
    >
      <WireGuardConfig rangeName={rangeName} config={config} defaultShown={false} />
    </Card>
  );
}

function VpnStep({
  rangeName,
  config,
  pending,
  onContinue,
}: {
  rangeName: string;
  config: string | null;
  pending: boolean;
  onContinue: () => void;
}) {
  return (
    <section className="rounded-lg border border-amber-400/30 bg-amber-400/[0.05] p-4">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wide text-amber-300">Action needed</p>
          <h2 className="mt-1 text-base font-semibold text-ink">Connect the VPN to continue the build</h2>
          <ol className="mt-2 flex flex-col gap-1 text-sm text-muted">
            <li>1. Copy or download the WireGuard configuration below.</li>
            <li>2. Import it into the WireGuard app and activate the tunnel.</li>
            <li>3. Continue the build to provision the servers.</li>
          </ol>
        </div>
        <Button disabled={pending} onClick={onContinue}>
          {pending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          {pending ? "Working…" : "Continue build"}
          {!pending ? <ArrowRight className="h-4 w-4" /> : null}
        </Button>
      </div>
      {config ? (
        <div className="mt-4">
          <WireGuardConfig rangeName={rangeName} config={config} defaultShown />
        </div>
      ) : null}
    </section>
  );
}

function useRange(rangeId: string) {
  const [range, setRange] = useState<RangeDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [removed, setRemoved] = useState(false);
  const [loading, setLoading] = useState(true);
  const requestId = useRef(0);
  const lastState = useRef<string | null>(null);

  const load = useCallback(async () => {
    const token = ++requestId.current;
    try {
      const next = await getRange(rangeId);
      if (requestId.current !== token) return;
      lastState.current = next.state;
      setRange(next);
      setRemoved(false);
      setError(null);
    } catch (err) {
      if (requestId.current !== token) return;
      if (err instanceof ApiError && err.status === 404 && lastState.current === "destroying") {
        setRange(null);
        setRemoved(true);
        setError(null);
        return;
      }
      setError(err instanceof Error ? err.message : "Could not load this range.");
    } finally {
      if (requestId.current === token) setLoading(false);
    }
  }, [rangeId]);

  useEffect(() => {
    setRange(null);
    setRemoved(false);
    setLoading(true);
    void load();
  }, [load]);

  const state = range?.state;
  useEffect(() => {
    if (!state || !isPollingState(state)) return;
    const timer = window.setInterval(() => {
      void load();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [state, load]);

  return { range, error, loading, removed, reload: load };
}
