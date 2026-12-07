import { Pencil, ShieldAlert, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";

import { updateChange } from "@/api/client";
import { OpenWarning, PerimeterEditor } from "@/components/perimeter/PerimeterEditor";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { useToast } from "@/components/ui/Toaster";
import { cn } from "@/lib/cn";
import { ANYWHERE, perimeterSet, sameSources } from "@/lib/perimeter";

/** Who can reach a range from outside, with an editor that applies a change as a range update. */
export function PerimeterSection({
  rangeId,
  network,
  perimeter,
  canUpdate,
  onUpdated,
}: {
  rangeId: string;
  network: string;
  perimeter: string[] | null;
  canUpdate: boolean;
  onUpdated: (logId?: string) => void;
}) {
  const toast = useToast();
  const current = perimeter ?? [];
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<string[]>(current);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const currentKey = current.join(",");

  useEffect(() => {
    if (!editing) setDraft(currentKey ? currentKey.split(",") : []);
  }, [currentKey, editing]);

  const open = perimeter === null || current.includes(ANYWHERE);
  const changed = !sameSources(draft, current);

  async function save() {
    setPending(true);
    setError(null);
    try {
      const outcome = await updateChange(rangeId, null, "terraform", [perimeterSet(draft, network)]);
      if ("success" in outcome) {
        if (!outcome.success) {
          setError(outcome.error || "The perimeter could not be changed.");
          return;
        }
        toast({ title: "Perimeter unchanged" });
        setEditing(false);
        onUpdated();
        return;
      }
      toast({ title: "Applying the new perimeter", description: "The range is building while Terraform applies it." });
      setEditing(false);
      onUpdated(outcome.log_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The perimeter could not be changed.");
    } finally {
      setPending(false);
    }
  }

  const Icon = open ? ShieldAlert : ShieldCheck;
  return (
    <Card
      icon={<Icon className={cn("h-4 w-4", open ? "text-amber-300" : "text-primary")} />}
      title="Perimeter"
      description={`Outside sources allowed into the internet-exposed segments of ${network} and the WireGuard gateway.`}
      actions={
        !editing && canUpdate ? (
          <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>
            <Pencil className="h-3.5 w-3.5" />
            Edit
          </Button>
        ) : null
      }
    >
      {editing ? (
        <div className="flex flex-col gap-3">
          <PerimeterEditor value={draft} onChange={setDraft} disabled={pending} />
          {error ? <p className="text-sm text-rose-300">{error}</p> : null}
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" disabled={pending || !changed || draft.length === 0} onClick={() => void save()}>
              {pending ? "Applying…" : "Apply"}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={pending}
              onClick={() => {
                setEditing(false);
                setError(null);
              }}
            >
              Cancel
            </Button>
            <span className="text-xs text-muted">Applying runs a range update. Servers are not provisioned again.</span>
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-2">
          {perimeter === null ? (
            <p className="text-sm text-amber-300">Not restricted. The template sets no perimeter.</p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {perimeter.map((source) => (
                <span key={source} className="rounded-md border border-line bg-canvas px-2 py-1 font-mono text-xs">
                  {source}
                </span>
              ))}
            </div>
          )}
          {perimeter !== null && perimeter.includes(ANYWHERE) ? <OpenWarning /> : null}
        </div>
      )}
    </Card>
  );
}
