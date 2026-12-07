import { Download, Loader2, Share2, Trash2, UserPlus, Users } from "lucide-react";
import { useState } from "react";

import { shareRange, unshareRange } from "@/api/client";
import type { ProvisionResult, ShareView, UpdateAccepted } from "@/api/types";
import { OpenWarning } from "@/components/perimeter/PerimeterEditor";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { CopyButton } from "@/components/ui/CopyButton";
import { Checkbox, Field, TextInput } from "@/components/ui/Field";
import { Modal } from "@/components/ui/Modal";
import { useToast } from "@/components/ui/Toaster";
import { formatRelative } from "@/lib/format";
import { ANYWHERE, parseSource } from "@/lib/perimeter";

const NAME = /^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$/;
const RESERVED = new Set(["client1", "server", "wg0"]);

function nameError(name: string, taken: readonly ShareView[]): string | undefined {
  if (!name) return "Enter a name, such as alice.";
  if (!NAME.test(name)) return "Use 1 to 32 lowercase letters, digits, or hyphens, starting and ending with a letter or digit.";
  if (RESERVED.has(name)) return `${name} is reserved by the WireGuard gateway.`;
  if (taken.some((share) => share.name === name)) return `The range is already shared with ${name}.`;
  return undefined;
}

/** A bare 0.0.0.0 means anywhere, the same as the CLI and the API. */
function sourceOf(raw: string, anywhere: boolean): { value: string } | { error: string } {
  if (anywhere || raw.trim() === "0.0.0.0") return { value: ANYWHERE };
  return parseSource(raw);
}

function download(rangeName: string, share: ShareView) {
  if (!share.config) return;
  const blob = new Blob([share.config], { type: "text/plain" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${rangeName.replace(/[^\w.-]+/g, "_") || "range"}-${share.name}.conf`;
  link.click();
  URL.revokeObjectURL(url);
}

/** People the range is shared with, each with their own WireGuard configuration. */
export function SharesSection({
  rangeId,
  rangeName,
  shares,
  canShare,
  onStarted,
}: {
  rangeId: string;
  rangeName: string;
  shares: ShareView[];
  canShare: boolean;
  onStarted: (logId?: string) => void;
}) {
  const toast = useToast();
  const [adding, setAdding] = useState(false);
  const [revoking, setRevoking] = useState<ShareView | null>(null);

  /** Report the outcome of a share or unshare request. A refusal returns its error. */
  function started(outcome: UpdateAccepted | ProvisionResult, title: string): string | null {
    if ("success" in outcome) {
      if (!outcome.success) return outcome.error || "The request was refused.";
      onStarted();
      return null;
    }
    toast({ title, description: "The range is building while the gateway is updated." });
    onStarted(outcome.log_id);
    return null;
  }

  return (
    <Card
      icon={<Users className="h-4 w-4" />}
      title="Shared access"
      description="Each person gets their own WireGuard configuration. Revoke it to delete their keys on the gateway."
      actions={
        canShare ? (
          <Button size="sm" variant="ghost" onClick={() => setAdding(true)}>
            <UserPlus className="h-3.5 w-3.5" />
            Share
          </Button>
        ) : null
      }
    >
      {shares.length === 0 ? (
        <p className="text-sm text-muted">Not shared with anyone.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line">
          {shares.map((share) => (
            <li key={share.name} className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-ink">{share.name}</p>
                  <p className="font-mono text-xs text-muted">
                    {share.address} from {share.source}
                  </p>
                  <p className="text-xs text-muted">
                    Shared {formatRelative(share.created_at)}
                    {share.added_source ? " · opened the perimeter" : ""}
                  </p>
                </div>
                {canShare ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={`Revoke ${share.name}`}
                    title="Revoke"
                    onClick={() => setRevoking(share)}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                ) : null}
              </div>
              {share.config ? (
                <div className="flex flex-wrap gap-2">
                  <CopyButton value={share.config} label={`WireGuard configuration for ${share.name}`} showLabel />
                  <Button size="sm" variant="secondary" onClick={() => download(rangeName, share)}>
                    <Download className="h-3.5 w-3.5" />
                    Download .conf
                  </Button>
                </div>
              ) : (
                <p className="text-xs text-amber-300">The configuration file is missing on this machine.</p>
              )}
            </li>
          ))}
        </ul>
      )}

      <ShareDialog
        open={adding}
        onOpenChange={setAdding}
        shares={shares}
        onSubmit={async (name, source) => {
          const error = started(await shareRange(rangeId, name, source, "terraform"), `Sharing with ${name}`);
          if (!error) setAdding(false);
          return error;
        }}
      />
      <RevokeDialog
        share={revoking}
        onOpenChange={(open) => {
          if (!open) setRevoking(null);
        }}
        onSubmit={async (share, keepSource) => {
          const error = started(
            await unshareRange(rangeId, share.name, keepSource, "terraform"),
            `Revoking ${share.name}`,
          );
          if (!error) setRevoking(null);
          return error;
        }}
      />
    </Card>
  );
}

function ShareDialog({
  open,
  onOpenChange,
  shares,
  onSubmit,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  shares: ShareView[];
  onSubmit: (name: string, source: string) => Promise<string | null>;
}) {
  const [name, setName] = useState("");
  const [source, setSource] = useState("");
  const [anywhere, setAnywhere] = useState(false);
  const [touched, setTouched] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const trimmed = name.trim();
  const badName = nameError(trimmed, shares);
  const parsed = sourceOf(source, anywhere);
  const badSource = "error" in parsed ? parsed.error : undefined;
  const isAnywhere = "value" in parsed && parsed.value === ANYWHERE;

  function reset(next: boolean) {
    if (!next) {
      setName("");
      setSource("");
      setAnywhere(false);
      setTouched(false);
      setError(null);
    }
    onOpenChange(next);
  }

  async function submit() {
    setTouched(true);
    if (badName || !("value" in parsed)) return;
    setPending(true);
    setError(null);
    try {
      const refused = await onSubmit(trimmed, parsed.value);
      if (refused) setError(refused);
      else reset(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The range could not be shared.");
    } finally {
      setPending(false);
    }
  }

  return (
    <Modal
      open={open}
      onOpenChange={reset}
      title="Share this range"
      description="Creates a WireGuard configuration for one person. If the perimeter does not admit their address yet, it is added."
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <Field label="Name" hint="Lowercase letters, digits, and hyphens." error={touched ? badName : undefined}>
          <TextInput value={name} onChange={(event) => setName(event.target.value)} placeholder="alice" autoFocus />
        </Field>
        <Field
          label="Their public IP address"
          hint="An address or prefix, such as 198.51.100.4 or 198.51.100.0/24."
          error={touched && !anywhere ? badSource : undefined}
        >
          <TextInput
            value={anywhere ? ANYWHERE : source}
            onChange={(event) => setSource(event.target.value)}
            placeholder="198.51.100.4"
            disabled={anywhere}
            className="font-mono"
          />
        </Field>
        <Checkbox
          label={`Allow from anywhere (${ANYWHERE})`}
          checked={anywhere}
          onChange={(event) => setAnywhere(event.target.checked)}
        />
        {isAnywhere ? <OpenWarning /> : null}
        {error ? <p className="text-sm text-rose-300">{error}</p> : null}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={() => reset(false)}>
            Cancel
          </Button>
          <Button type="submit" disabled={pending}>
            {pending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Share2 className="h-4 w-4" />}
            {pending ? "Working…" : "Share"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function RevokeDialog({
  share,
  onOpenChange,
  onSubmit,
}: {
  share: ShareView | null;
  onOpenChange: (open: boolean) => void;
  onSubmit: (share: ShareView, keepSource: boolean) => Promise<string | null>;
}) {
  const [keepSource, setKeepSource] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    if (!share) return;
    setPending(true);
    setError(null);
    try {
      const refused = await onSubmit(share, keepSource);
      if (refused) setError(refused);
      else setKeepSource(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The share could not be revoked.");
    } finally {
      setPending(false);
    }
  }

  return (
    <Modal
      open={share !== null}
      onOpenChange={(open) => {
        if (!open) {
          setKeepSource(false);
          setError(null);
        }
        onOpenChange(open);
      }}
      title={share ? `Revoke ${share.name}?` : "Revoke share"}
      description="Their peer and keys are deleted from the gateway, so the configuration they hold stops working."
    >
      <div className="flex flex-col gap-4">
        {share?.added_source ? (
          <Checkbox
            label={`Keep ${share.source} in the perimeter`}
            checked={keepSource}
            onChange={(event) => setKeepSource(event.target.checked)}
          />
        ) : null}
        {error ? <p className="text-sm text-rose-300">{error}</p> : null}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="danger" disabled={pending} onClick={() => void submit()}>
            {pending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />}
            {pending ? "Working…" : "Revoke"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
