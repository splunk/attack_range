import {
  AlertTriangle,
  ArrowRight,
  ChevronRight,
  CircleCheck,
  LayoutTemplate,
  Loader2,
  Plus,
  Rocket,
} from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { listImages, listRanges, listTemplates } from "@/api/client";
import type { RangeSummary, TemplateSummary } from "@/api/types";
import { ProviderBadge, providerLabel, templateTitle } from "@/components/ranges/TemplatePicker";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Notice } from "@/components/ui/Notice";
import { Page } from "@/components/ui/Page";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { Tooltip } from "@/components/ui/Tooltip";
import { useAsync } from "@/hooks/useAsync";
import { cn } from "@/lib/cn";
import { formatRelative, formatWhen } from "@/lib/format";
import { chartColor, isPollingState, stateLabel } from "@/lib/states";

const IN_PROGRESS = new Set(["created", "building", "simulation", "destroying"]);
const ATTENTION = new Set(["build_failed", "destroy_failed", "wait_for_vpn"]);
/** Order of states in the distribution bar: healthy first, then work, then problems. */
const STATE_ORDER = ["built", "simulation", "created", "building", "wait_for_vpn", "destroying", "build_failed", "destroy_failed"];

/** Fill classes for the tremor colour names used by StatusBadge. */
const FILL: Record<string, string> = {
  slate: "bg-slate-400",
  blue: "bg-blue-400",
  amber: "bg-amber-400",
  emerald: "bg-emerald-400",
  rose: "bg-rose-400",
  orange: "bg-orange-400",
  cyan: "bg-cyan-400",
  gray: "bg-gray-500",
};

export function DashboardPage() {
  const ranges = useAsync(() => listRanges(false), []);
  const templates = useAsync(() => listTemplates(), []);
  const images = useAsync(() => listImages(), []);

  const all = ranges.data?.ranges ?? [];
  const firstLoad = ranges.loading && !ranges.data;
  const anyLive = all.some((range) => isPollingState(range.state));

  // Keep the overview current while something is building or being destroyed.
  const reloadRanges = useRef(ranges.reload);
  reloadRanges.current = ranges.reload;
  useEffect(() => {
    if (!anyLive) return;
    const timer = window.setInterval(() => reloadRanges.current(), 5000);
    return () => window.clearInterval(timer);
  }, [anyLive]);

  const built = all.filter((range) => range.state === "built");
  const working = all.filter((range) => IN_PROGRESS.has(range.state));
  const attention = all.filter((range) => ATTENTION.has(range.state));
  const recent = [...all].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, 8);
  const templateList = templates.data?.templates ?? [];
  const imageCount = images.data?.images.length ?? null;

  return (
    <Page
      title="Dashboard"
      description="Ranges, templates, and images on this machine."
      actions={
        <Link to="/ranges/new">
          <Button>
            <Plus className="h-4 w-4" />
            Build a range
          </Button>
        </Link>
      }
    >
      {ranges.error ? (
        <Notice title="Ranges are unavailable" tone="error">
          <p>{ranges.error}</p>
          <Button className="mt-3" variant="secondary" onClick={ranges.reload}>
            Retry
          </Button>
        </Notice>
      ) : null}

      <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Tile
          to="/ranges?state=built"
          icon={<CircleCheck className="h-4 w-4" />}
          tone="ok"
          label="Ready"
          value={firstLoad ? null : built.length}
          caption="Built and reachable"
        />
        <Tile
          to="/ranges?state=building"
          icon={anyLive ? <Loader2 className="h-4 w-4 animate-spin" /> : <Rocket className="h-4 w-4" />}
          tone="info"
          label="In progress"
          value={firstLoad ? null : working.length}
          caption={anyLive ? "Refreshing every few seconds" : "Building or destroying"}
        />
        <Tile
          to={attention[0] ? `/ranges?state=${attention[0].state}` : "/ranges"}
          icon={<AlertTriangle className="h-4 w-4" />}
          tone={attention.length > 0 ? "warning" : "muted"}
          label="Needs attention"
          value={firstLoad ? null : attention.length}
          caption={attention.length > 0 ? "Failed or waiting for VPN" : "Nothing to do"}
        />
        <Tile
          to="/templates"
          icon={<LayoutTemplate className="h-4 w-4" />}
          tone="muted"
          label="Templates"
          value={templates.loading && !templates.data ? null : templateList.length}
          caption={imageCount === null ? "Images not loaded" : `${imageCount} ${imageCount === 1 ? "image" : "images"} uploaded`}
        />
      </section>

      {attention.length > 0 ? <AttentionList ranges={attention} /> : null}

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <Card
          title="Ranges"
          description="Most recently updated first."
          actions={
            all.length > 0 ? (
              <Link to="/ranges" className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline">
                View all
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            ) : null
          }
          bodyClassName="p-0"
        >
          {firstLoad ? (
            <RowSkeleton />
          ) : all.length === 0 ? (
            <div className="flex flex-col items-center gap-3 px-6 py-12 text-center">
              <span className="flex h-10 w-10 items-center justify-center rounded-full border border-line bg-canvas text-primary">
                <Rocket className="h-5 w-5" />
              </span>
              <div>
                <p className="text-sm font-medium text-ink">No ranges yet</p>
                <p className="mt-1 text-sm text-muted">Build one from a template to get started.</p>
              </div>
              <Link to="/ranges/new">
                <Button>Build a range</Button>
              </Link>
            </div>
          ) : (
            <ul>
              {recent.map((range) => (
                <RangeRow key={range.id} range={range} />
              ))}
            </ul>
          )}
        </Card>

        <div className="flex flex-col gap-4">
          <StateDistribution ranges={all} loading={firstLoad} />
          <ProviderList ranges={all} />
        </div>
      </div>

      <TemplateShelf
        templates={templateList}
        loading={templates.loading && !templates.data}
        error={templates.error}
      />

      {images.data?.error || images.error ? (
        <Notice title="Images are unavailable" tone="warning">
          {images.data?.error || images.error}
        </Notice>
      ) : null}
    </Page>
  );
}

const TILE_TONE = {
  ok: "text-primary",
  info: "text-blue-300",
  warning: "text-amber-300",
  muted: "text-muted",
} as const;

function Tile({
  to,
  icon,
  tone,
  label,
  value,
  caption,
}: {
  to: string;
  icon: ReactNode;
  tone: keyof typeof TILE_TONE;
  label: string;
  value: number | null;
  caption: string;
}) {
  return (
    <Link
      to={to}
      className={cn(
        "group flex flex-col rounded-lg border bg-card px-4 py-3.5 hover:border-white/20",
        tone === "warning" ? "border-amber-400/30" : "border-line",
      )}
    >
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-2 text-xs font-medium text-muted">
          <span className={TILE_TONE[tone]}>{icon}</span>
          {label}
        </span>
        <ChevronRight className="h-4 w-4 text-muted opacity-0 transition-opacity group-hover:opacity-100" />
      </div>
      <span className="mt-2 text-3xl font-semibold tabular-nums tracking-tight text-ink">
        {value === null ? <span className="inline-block h-8 w-10 animate-pulse rounded bg-white/5" /> : value}
      </span>
      <span className="mt-1 truncate text-xs text-muted">{caption}</span>
    </Link>
  );
}

function AttentionList({ ranges }: { ranges: RangeSummary[] }) {
  return (
    <section className="rounded-lg border border-amber-400/30 bg-amber-400/[0.04]">
      <header className="flex items-center gap-2 border-b border-amber-400/20 px-4 py-2.5">
        <AlertTriangle className="h-4 w-4 text-amber-300" />
        <h2 className="text-sm font-medium text-ink">
          {ranges.length === 1 ? "1 range needs attention" : `${ranges.length} ranges need attention`}
        </h2>
      </header>
      <ul>
        {ranges.map((range) => (
          <li key={range.id} className="border-t border-amber-400/10 first:border-t-0">
            <Link
              to={`/ranges/${range.id}`}
              className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 hover:bg-white/[0.03]"
            >
              <span className="font-medium text-ink">{range.name}</span>
              <StatusBadge state={range.state} />
              <span className="min-w-0 flex-1 truncate text-xs text-muted">
                {range.state === "wait_for_vpn" ? "Connect the WireGuard VPN, then continue the build." : range.error || ""}
              </span>
              <span className="inline-flex items-center gap-1 text-xs font-medium text-primary">
                {range.state === "wait_for_vpn" ? "Continue" : "Open"}
                <ArrowRight className="h-3.5 w-3.5" />
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

function RangeRow({ range }: { range: RangeSummary }) {
  const live = isPollingState(range.state);
  return (
    <li className="border-t border-line first:border-t-0">
      <Link to={`/ranges/${range.id}`} className="group flex items-center gap-3 px-4 py-3 hover:bg-white/[0.03]">
        <span className="relative flex h-2.5 w-2.5 shrink-0">
          {live ? (
            <span className={cn("absolute inline-flex h-full w-full animate-ping rounded-full opacity-60", FILL[chartColor(range.state)])} />
          ) : null}
          <span className={cn("relative inline-flex h-2.5 w-2.5 rounded-full", FILL[chartColor(range.state)])} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="truncate font-medium text-ink group-hover:text-primary">{range.name}</span>
            <ProviderBadge provider={range.provider} />
          </div>
          <p className="mt-0.5 truncate text-xs text-muted">
            {[range.location, range.user_name].filter(Boolean).join(" · ")}
          </p>
        </div>
        <div className="hidden shrink-0 sm:block">
          <StatusBadge state={range.state} />
        </div>
        <Tooltip content={formatWhen(range.updated_at)}>
          <span className="hidden w-24 shrink-0 text-right text-xs text-muted md:block">
            {formatRelative(range.updated_at)}
          </span>
        </Tooltip>
        <ChevronRight className="h-4 w-4 shrink-0 text-muted" />
      </Link>
    </li>
  );
}

/** Part-to-whole of range states: one segmented bar plus a labelled legend with counts. */
function StateDistribution({ ranges, loading }: { ranges: RangeSummary[]; loading: boolean }) {
  const totals = new Map<string, number>();
  for (const range of ranges) totals.set(range.state, (totals.get(range.state) ?? 0) + 1);
  const rows = [...totals.entries()].sort(
    ([a], [b]) => rank(a) - rank(b) || a.localeCompare(b),
  );
  const total = ranges.length;

  return (
    <Card title="Range states" description={loading ? "Loading…" : `${total} ${total === 1 ? "range" : "ranges"}`}>
      {total === 0 ? (
        <p className="text-sm text-muted">{loading ? " " : "No ranges to show."}</p>
      ) : (
        <div className="flex flex-col gap-4">
          <div className="flex h-2.5 gap-[2px] overflow-hidden rounded" role="img" aria-label={describe(rows, total)}>
            {rows.map(([state, value]) => (
              <Tooltip key={state} content={`${stateLabel(state)}: ${value} of ${total}`}>
                <span
                  className={cn("h-full first:rounded-l last:rounded-r", FILL[chartColor(state)])}
                  style={{ width: `${(value / total) * 100}%` }}
                />
              </Tooltip>
            ))}
          </div>
          <ul className="flex flex-col gap-2">
            {rows.map(([state, value]) => (
              <li key={state}>
                <Link
                  to={`/ranges?state=${state}`}
                  className="flex items-center gap-2 rounded px-1 py-0.5 text-sm hover:bg-white/[0.03]"
                >
                  <span className={cn("h-2 w-2 shrink-0 rounded-sm", FILL[chartColor(state)])} />
                  <span className="flex-1 capitalize text-ink">{stateLabel(state)}</span>
                  <span className="tabular-nums text-muted">{value}</span>
                  <span className="w-10 text-right text-xs tabular-nums text-muted">
                    {Math.round((value / total) * 100)}%
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}

function ProviderList({ ranges }: { ranges: RangeSummary[] }) {
  const totals = new Map<string, number>();
  for (const range of ranges) totals.set(range.provider, (totals.get(range.provider) ?? 0) + 1);
  const rows = [...totals.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  if (rows.length === 0) return null;
  return (
    <Card title="Providers">
      <ul className="flex flex-col gap-2">
        {rows.map(([provider, value]) => (
          <li key={provider}>
            <Link
              to={`/ranges?provider=${provider}`}
              className="flex items-center gap-2 rounded px-1 py-0.5 text-sm hover:bg-white/[0.03]"
            >
              <ProviderBadge provider={provider} />
              <span className="flex-1 text-ink">{providerLabel(provider)}</span>
              <span className="tabular-nums text-muted">
                {value} {value === 1 ? "range" : "ranges"}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function TemplateShelf({
  templates,
  loading,
  error,
}: {
  templates: TemplateSummary[];
  loading: boolean;
  error: string | null;
}) {
  const shown = templates.slice(0, 6);
  return (
    <section className="flex flex-col gap-3">
      <div className="flex items-end justify-between gap-3">
        <div>
          <h2 className="text-sm font-medium text-ink">Start from a template</h2>
          <p className="mt-0.5 text-xs text-muted">Opens the build form with the template selected.</p>
        </div>
        <Link to="/templates" className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline">
          All templates
          <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </div>
      {error ? (
        <Notice title="Templates are unavailable" tone="error">
          {error}
        </Notice>
      ) : loading ? (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 3 }, (_, index) => (
            <div key={index} className="h-[5.5rem] animate-pulse rounded-lg border border-line bg-card" />
          ))}
        </div>
      ) : shown.length === 0 ? (
        <p className="rounded-lg border border-dashed border-line px-4 py-6 text-center text-sm text-muted">
          No templates yet. <Link to="/templates/new" className="text-primary hover:underline">Save one</Link>.
        </p>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {shown.map((template) => (
            <Link
              key={template.name}
              to={`/ranges/new?template=${encodeURIComponent(template.name)}`}
              className="group flex flex-col gap-2 rounded-lg border border-line bg-card p-4 hover:border-primary/50"
            >
              <div className="flex items-start justify-between gap-2">
                <span className="text-sm font-medium text-ink">{templateTitle(template)}</span>
                <ProviderBadge provider={template.provider} />
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="truncate font-mono text-[11px] text-muted">{template.name}</span>
                <span className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-primary opacity-0 transition-opacity group-hover:opacity-100">
                  Build
                  <ArrowRight className="h-3.5 w-3.5" />
                </span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}

function RowSkeleton() {
  return (
    <ul aria-label="Loading ranges">
      {Array.from({ length: 3 }, (_, index) => (
        <li key={index} className="flex items-center gap-3 border-t border-line px-4 py-3 first:border-t-0">
          <span className="h-2.5 w-2.5 rounded-full bg-white/10" />
          <span className="h-4 w-40 animate-pulse rounded bg-white/5" />
          <span className="ml-auto h-4 w-16 animate-pulse rounded bg-white/5" />
        </li>
      ))}
    </ul>
  );
}

function rank(state: string): number {
  const index = STATE_ORDER.indexOf(state);
  return index === -1 ? STATE_ORDER.length : index;
}

function describe(rows: [string, number][], total: number): string {
  return `Range states: ${rows.map(([state, value]) => `${stateLabel(state)} ${value} of ${total}`).join(", ")}`;
}
