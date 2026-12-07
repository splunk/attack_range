import { Globe, Plus, X } from "lucide-react";
import { useState, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/Button";
import { TextInput } from "@/components/ui/Field";
import { ANYWHERE, parseSource } from "@/lib/perimeter";

/** Edit a list of perimeter sources: add an address or prefix, remove one, or open to anywhere. */
export function PerimeterEditor({
  value,
  onChange,
  disabled,
}: {
  value: string[];
  onChange: (next: string[]) => void;
  disabled?: boolean;
}) {
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);

  function add() {
    const parsed = parseSource(draft);
    if ("error" in parsed) {
      setError(parsed.error);
      return;
    }
    setError(null);
    setDraft("");
    if (value.includes(parsed.value)) return;
    onChange(parsed.value === ANYWHERE ? [ANYWHERE] : [...value.filter((source) => source !== ANYWHERE), parsed.value]);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter") {
      event.preventDefault();
      add();
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2">
        {value.map((source) => (
          <span
            key={source}
            className="inline-flex items-center gap-1.5 rounded-md border border-line bg-canvas py-1 pl-2 pr-1 font-mono text-xs"
          >
            {source}
            <button
              type="button"
              className="rounded p-0.5 text-muted hover:text-ink disabled:opacity-50"
              aria-label={`Remove ${source}`}
              disabled={disabled}
              onClick={() => onChange(value.filter((item) => item !== source))}
            >
              <X className="h-3 w-3" />
            </button>
          </span>
        ))}
        {value.length === 0 ? <span className="text-xs text-muted">No sources yet. Add at least one.</span> : null}
      </div>
      <div className="flex flex-wrap gap-2">
        <TextInput
          className="max-w-xs font-mono text-xs"
          value={draft}
          disabled={disabled}
          placeholder="198.51.100.4 or 198.51.100.0/24"
          aria-label="Address or prefix to allow"
          spellCheck={false}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
        />
        <Button type="button" size="sm" variant="secondary" disabled={disabled || !draft.trim()} onClick={add}>
          <Plus className="h-3.5 w-3.5" />
          Add
        </Button>
        {!value.includes(ANYWHERE) ? (
          <Button type="button" size="sm" variant="ghost" disabled={disabled} onClick={() => onChange([ANYWHERE])}>
            <Globe className="h-3.5 w-3.5" />
            Allow anywhere
          </Button>
        ) : null}
      </div>
      {error ? <p className="text-xs text-rose-300">{error}</p> : null}
      {value.includes(ANYWHERE) ? <OpenWarning /> : null}
    </div>
  );
}

export function OpenWarning() {
  return (
    <p className="text-xs leading-5 text-amber-300">
      {ANYWHERE} lets any address on the internet reach the internet-exposed segments and the WireGuard gateway.
      Replace it with your own address or office prefix to keep the lab private.
    </p>
  );
}
