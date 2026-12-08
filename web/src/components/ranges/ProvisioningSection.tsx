import { CheckCircle2, CircleDashed, Play, RotateCcw, XCircle } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { provisionServers } from "@/api/client";
import type { RoleResultView, ServerProvisioningView } from "@/api/types";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { Notice } from "@/components/ui/Notice";
import { EmptyState } from "@/components/ui/StateMessage";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { useToast } from "@/components/ui/Toaster";
import { Tooltip } from "@/components/ui/Tooltip";
import { cn } from "@/lib/cn";
import { formatRelative, formatWhen } from "@/lib/format";

/** Server states worth running again. */
const UNFINISHED = new Set(["failed", "not_started", "interrupted"]);

const ROLE_STYLE: Record<RoleResultView["status"], string> = {
  succeeded: "border-emerald-400/30 bg-emerald-400/[0.08] text-emerald-200",
  failed: "border-rose-400/40 bg-rose-400/[0.10] text-rose-200",
  not_run: "border-line bg-white/[0.03] text-muted",
};

/** The last Ansible run of each server, role by role, with a way to run chosen servers again. */
export function ProvisioningSection({
  rangeId,
  servers,
  error,
  canProvision,
  needsVpn,
  onStarted,
}: {
  rangeId: string;
  servers: ServerProvisioningView[];
  error?: string | null;
  /** The range is built or build failed, so provisioning can start. */
  canProvision: boolean;
  /** The servers are reached through the WireGuard tunnel. */
  needsVpn: boolean;
  onStarted: (logId?: string) => void;
}) {
  const toast = useToast();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [confirming, setConfirming] = useState(false);
  const [pending, setPending] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const selectable = useMemo(
    () => (canProvision ? servers.filter((server) => server.can_provision) : []),
    [servers, canProvision],
  );
  const unfinished = useMemo(() => selectable.filter((server) => UNFINISHED.has(server.status)), [selectable]);
  const chosen = selectable.filter((server) => selected.has(server.server)).map((server) => server.server);
  const allSelected = selectable.length > 0 && chosen.length === selectable.length;

  // Forget servers that can no longer be provisioned, for example while the range is building.
  useEffect(() => {
    const names = new Set(selectable.map((server) => server.server));
    setSelected((current) => {
      const kept = [...current].filter((name) => names.has(name));
      return kept.length === current.size ? current : new Set(kept);
    });
  }, [selectable]);

  function toggle(name: string) {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });
  }

  function toggleAll() {
    setSelected(allSelected ? new Set() : new Set(selectable.map((server) => server.server)));
  }

  async function onProvision() {
    setPending(true);
    setActionError(null);
    try {
      const outcome = await provisionServers(rangeId, chosen);
      if ("success" in outcome) {
        if (!outcome.success) {
          setActionError(outcome.error || "The request was refused.");
          setConfirming(false);
          return;
        }
        onStarted();
      } else {
        toast({
          title: "Provisioning started",
          description: `${chosen.join(", ")} ${chosen.length === 1 ? "is" : "are"} being provisioned.`,
        });
        onStarted(outcome.log_id);
      }
      setSelected(new Set());
      setConfirming(false);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not start provisioning.");
      setConfirming(false);
    } finally {
      setPending(false);
    }
  }

  if (servers.length === 0 && !error) {
    return <EmptyState title="Nothing to provision">No server in this range declares Ansible roles.</EmptyState>;
  }

  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-sm font-medium">Provisioning</h2>
          <p className="mt-0.5 text-xs text-muted">
            How the last Ansible run of each server ended, role by role. Select servers to run their roles again.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {unfinished.length > 0 ? (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => setSelected(new Set(unfinished.map((server) => server.server)))}
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Select failed ({unfinished.length})
            </Button>
          ) : null}
          <Button size="sm" disabled={chosen.length === 0 || pending} onClick={() => setConfirming(true)}>
            <Play className="h-3.5 w-3.5" />
            {chosen.length > 0 ? `Run again (${chosen.length})` : "Run again"}
          </Button>
        </div>
      </div>

      {error ? (
        <Notice title="Provisioning results" tone="warning">
          {error}
        </Notice>
      ) : null}
      {actionError ? (
        <Notice title="Could not start provisioning" tone="error">
          {actionError}
        </Notice>
      ) : null}
      {!canProvision ? (
        <p className="text-xs text-muted">Servers can be provisioned again once the range is built or build failed.</p>
      ) : null}

      <div className="overflow-hidden rounded-lg border border-line bg-card">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[44rem] border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-line bg-sidebar text-xs uppercase tracking-wide text-muted">
                <th scope="col" className="w-10 px-3 py-2">
                  <input
                    type="checkbox"
                    aria-label="Select every server"
                    checked={allSelected}
                    disabled={selectable.length === 0}
                    onChange={toggleAll}
                  />
                </th>
                <th scope="col" className="px-3 py-2 font-medium">Server</th>
                <th scope="col" className="px-3 py-2 font-medium">Status</th>
                <th scope="col" className="px-3 py-2 font-medium">Roles</th>
                <th scope="col" className="px-3 py-2 font-medium">Last run</th>
              </tr>
            </thead>
            <tbody>
              {servers.map((server) => (
                <ServerRow
                  key={server.server}
                  server={server}
                  selectable={selectable.includes(server)}
                  selected={selected.has(server.server)}
                  onToggle={() => toggle(server.server)}
                />
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <Modal
        open={confirming}
        onOpenChange={setConfirming}
        title={`Provision ${chosen.length === 1 ? chosen[0] : `${chosen.length} servers`} again?`}
        description="Their Ansible roles run again. Documents and infrastructure stay as they are."
      >
        <ul className="flex flex-wrap gap-1.5">
          {chosen.map((name) => (
            <li key={name} className="rounded bg-white/5 px-2 py-0.5 font-mono text-xs text-ink">
              {name}
            </li>
          ))}
        </ul>
        <p className="mt-3 text-sm text-muted">
          The range is building while the roles run, then built, or build failed when a server still fails.
          {needsVpn ? " Keep the WireGuard tunnel connected: the servers are reached through it." : ""}
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirming(false)}>
            Cancel
          </Button>
          <Button disabled={pending || chosen.length === 0} onClick={() => void onProvision()}>
            <Play className="h-4 w-4" />
            {pending ? "Starting…" : "Provision"}
          </Button>
        </div>
      </Modal>
    </section>
  );
}

function ServerRow({
  server,
  selectable,
  selected,
  onToggle,
}: {
  server: ServerProvisioningView;
  selectable: boolean;
  selected: boolean;
  onToggle: () => void;
}) {
  const when = server.finished_at ?? server.started_at;
  const showError = server.error && server.status !== "succeeded";
  return (
    <>
      <tr className={cn("border-t border-line align-top hover:bg-white/[0.03]", selected && "bg-primary/[0.05]")}>
        <td className="px-3 py-2.5">
          <input
            type="checkbox"
            aria-label={`Select ${server.server}`}
            checked={selected}
            disabled={!selectable}
            onChange={onToggle}
          />
        </td>
        <td className="px-3 py-2.5">
          <p className="font-medium text-ink">{server.server}</p>
          {!server.can_provision ? <p className="text-xs text-muted">No address yet</p> : null}
        </td>
        <td className="px-3 py-2.5">
          <StatusBadge state={server.status} />
        </td>
        <td className="px-3 py-2.5">
          <ol className="flex flex-wrap gap-1.5">
            {server.roles.map((role, index) => (
              <RoleChip key={`${role.role}-${index}`} role={role} />
            ))}
          </ol>
        </td>
        <td className="whitespace-nowrap px-3 py-2.5 text-xs text-muted">
          {when ? (
            <Tooltip content={formatWhen(when)}>
              <span>{formatRelative(when)}</span>
            </Tooltip>
          ) : (
            "—"
          )}
          {server.attempts > 1 ? <p>{server.attempts} attempts</p> : null}
        </td>
      </tr>
      {showError ? (
        <tr className="border-t-0">
          <td />
          <td colSpan={4} className="px-3 pb-3">
            <pre className="max-h-40 overflow-auto whitespace-pre-wrap break-words rounded-md border border-rose-400/20 bg-rose-400/[0.04] p-2.5 font-mono text-xs leading-5 text-rose-100">
              {server.error}
            </pre>
          </td>
        </tr>
      ) : null}
    </>
  );
}

function RoleChip({ role }: { role: RoleResultView }) {
  const Icon = role.status === "succeeded" ? CheckCircle2 : role.status === "failed" ? XCircle : CircleDashed;
  const detail =
    role.status === "failed"
      ? `${role.failed_task ? `${role.failed_task}: ` : ""}${role.error ?? "failed"}`
      : role.status === "succeeded"
        ? `${role.ok ?? 0} ok, ${role.changed ?? 0} changed, ${role.skipped ?? 0} skipped`
        : "Did not run";
  return (
    <li>
      <Tooltip content={detail}>
        <span
          className={cn(
            "inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-mono text-xs",
            ROLE_STYLE[role.status],
          )}
        >
          <Icon className="h-3 w-3" aria-hidden="true" />
          {role.role}
          <span className="sr-only">{role.status.replaceAll("_", " ")}</span>
        </span>
      </Tooltip>
    </li>
  );
}
