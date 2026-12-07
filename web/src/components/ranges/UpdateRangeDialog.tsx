import { AlertTriangle, FileCode2, FilePlus2, RotateCcw, Trash2, Upload } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type DragEvent } from "react";

import { updateAddDocuments, updateChangeDocuments, updateRemove } from "@/api/client";
import type { ProvisionResult, UpdateAccepted } from "@/api/types";
import { describe, isDocumentFile } from "@/components/ranges/ConfigBrowser";
import { ProvisionResultView } from "@/components/ranges/ProvisionResultView";
import { Button } from "@/components/ui/Button";
import { CodeEditor } from "@/components/ui/CodeEditor";
import { TextInput } from "@/components/ui/Field";
import { Modal } from "@/components/ui/Modal";
import { Tab, TabList, TabPanel, Tabs } from "@/components/ui/Tabs";
import { cn } from "@/lib/cn";

type Mode = "add" | "edit" | "delete";

const NEW_FILE_PLACEHOLDER = `# A Server, ServerBinding, Network, or NetworkBinding document.
# The file name is free; documents are matched by kind and metadata.name.
kind: Server
metadata:
  name: my-server
spec:
  ...`;

export function UpdateRangeDialog({
  open,
  onOpenChange,
  rangeId,
  files,
  contents,
  onUpdated,
  onReload,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  rangeId: string;
  files: string[];
  contents: Record<string, string>;
  onUpdated: (logId?: string) => void;
  /** Fetch the range again, for example when file contents are missing. */
  onReload: () => Promise<void> | void;
}) {
  const documents = useMemo(() => files.filter(isDocumentFile), [files]);
  const [mode, setMode] = useState<Mode>("edit");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ProvisionResult | null>(null);

  useEffect(() => {
    if (!open) {
      setError(null);
      setResult(null);
      setPending(false);
    }
  }, [open]);

  useEffect(() => {
    setError(null);
    setResult(null);
  }, [mode]);

  async function run(work: () => Promise<ProvisionResult | UpdateAccepted>) {
    setPending(true);
    setError(null);
    setResult(null);
    try {
      const next = await work();
      if ("success" in next) {
        setResult(next);
        if (next.success) onUpdated();
        return;
      }
      onUpdated(next.log_id);
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed.");
    } finally {
      setPending(false);
    }
  }

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      size="xl"
      title="Update range"
      description="Changes are applied with Terraform. The range moves to building until that finishes."
    >
      <Tabs value={mode} onValueChange={(value) => setMode(value as Mode)}>
        <TabList>
          <Tab value="edit">
            <FileCode2 className="h-4 w-4" />
            Edit configuration
          </Tab>
          <Tab value="add">
            <FilePlus2 className="h-4 w-4" />
            Add file
          </Tab>
          <Tab value="delete">
            <Trash2 className="h-4 w-4" />
            Delete files
          </Tab>
        </TabList>

        <TabPanel value="edit" className="gap-4 pt-4" keepMounted>
          {open ? (
            <EditFiles
              documents={documents}
              contents={contents}
              pending={pending}
              onReload={onReload}
              onApply={(changed) => void run(() => updateChangeDocuments(rangeId, changed, "terraform"))}
            />
          ) : null}
        </TabPanel>
        <TabPanel value="add" className="gap-4 pt-4" keepMounted>
          {open ? (
            <AddFile
              existing={documents}
              pending={pending}
              onAdd={(name, text) => void run(() => updateAddDocuments(rangeId, { [name]: text }, "terraform"))}
            />
          ) : null}
        </TabPanel>
        <TabPanel value="delete" className="gap-4 pt-4">
          {open ? (
            <DeleteFiles
              documents={documents}
              pending={pending}
              onDelete={(names) => void run(() => updateRemove(rangeId, names, "terraform"))}
            />
          ) : null}
        </TabPanel>
      </Tabs>

      {error ? (
        <p className="mt-4 rounded-md border border-rose-400/30 bg-rose-400/[0.06] px-3 py-2 text-sm text-rose-300">{error}</p>
      ) : null}
      {result ? (
        <div className="mt-4">
          <ProvisionResultView result={result} />
        </div>
      ) : null}
    </Modal>
  );
}

function EditFiles({
  documents,
  contents,
  pending,
  onReload,
  onApply,
}: {
  documents: string[];
  contents: Record<string, string>;
  pending: boolean;
  onReload: () => Promise<void> | void;
  onApply: (changed: Record<string, string>) => void;
}) {
  const editable = documents;
  const [selected, setSelected] = useState<string | null>(editable[0] ?? null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [reloading, setReloading] = useState(false);

  if (editable.length === 0) {
    return <p className="py-8 text-center text-sm text-muted">This range has no config files.</p>;
  }

  const changed = Object.fromEntries(Object.entries(drafts).filter(([file, text]) => text !== contents[file]));
  const changedCount = Object.keys(changed).length;
  const current = selected && editable.includes(selected) ? selected : editable[0];
  const loaded = contents[current] !== undefined;
  const text = drafts[current] ?? contents[current] ?? "";
  const problem = jsonProblem(current, text);
  const invalid = Object.entries(changed).find(([file, value]) => jsonProblem(file, value));

  return (
    <>
      <div className="grid gap-4 md:grid-cols-[15rem_minmax(0,1fr)]">
        <FileList
          files={editable}
          selected={current}
          onSelect={setSelected}
          marker={(file) => (file in changed ? "modified" : null)}
        />
        <div className="flex min-w-0 flex-col gap-2">
          <div className="flex items-center justify-between gap-2">
            <p className="truncate font-mono text-sm text-ink">{current}</p>
            {current in changed ? (
              <Button
                size="sm"
                variant="ghost"
                onClick={() =>
                  setDrafts((all) => {
                    const next = { ...all };
                    delete next[current];
                    return next;
                  })
                }
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Revert
              </Button>
            ) : null}
          </div>
          {loaded ? (
            <CodeEditor
              aria-label={`Contents of ${current}`}
              value={text}
              onChange={(value) => setDrafts((all) => ({ ...all, [current]: value }))}
              disabled={pending}
              invalid={Boolean(problem)}
              className="h-[26rem]"
            />
          ) : (
            <div className="flex h-[26rem] flex-col items-center justify-center gap-3 rounded-md border border-dashed border-line bg-canvas px-6 text-center">
              <p className="text-sm text-muted">The contents of this file were not loaded.</p>
              <Button
                size="sm"
                variant="secondary"
                disabled={reloading}
                onClick={async () => {
                  setReloading(true);
                  try {
                    await onReload();
                  } finally {
                    setReloading(false);
                  }
                }}
              >
                <RotateCcw className={cn("h-3.5 w-3.5", reloading && "animate-spin")} />
                {reloading ? "Loading…" : "Load contents"}
              </Button>
            </div>
          )}
          {problem ? <p className="text-xs text-rose-300">{problem}</p> : null}
        </div>
      </div>
      <Footer
        hint="Every document must stay in the range: keep its kind and metadata.name. Only changed files are sent."
      >
        <Button disabled={pending || changedCount === 0 || Boolean(invalid)} onClick={() => onApply(changed)}>
          {pending ? "Applying…" : changedCount > 1 ? `Apply ${changedCount} changes` : "Apply changes"}
        </Button>
      </Footer>
    </>
  );
}

function AddFile({
  existing,
  pending,
  onAdd,
}: {
  existing: string[];
  pending: boolean;
  onAdd: (name: string, text: string) => void;
}) {
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const [dragging, setDragging] = useState(false);
  const picker = useRef<HTMLInputElement>(null);

  const trimmed = name.trim();
  const nameProblem = !trimmed
    ? null
    : trimmed.includes("/") || trimmed.startsWith(".")
      ? "Use a plain file name, without folders."
      : !/\.(ya?ml|json)$/i.test(trimmed)
        ? "The name must end in .yaml, .yml, or .json."
        : existing.includes(trimmed)
          ? "A file with this name is already in the range. Edit it instead."
          : null;
  const contentProblem = trimmed ? jsonProblem(trimmed, text) : null;

  async function load(file: File | undefined) {
    if (!file) return;
    setText(await file.text());
    if (!trimmed) setName(file.name);
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    void load(event.dataTransfer.files[0]);
  }

  return (
    <>
      <div className="flex flex-wrap items-end gap-3">
        <label className="block min-w-[16rem] flex-1">
          <span className="mb-1.5 block text-sm text-ink">File name</span>
          <TextInput
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="my-server.server.yaml"
            spellCheck={false}
            aria-invalid={Boolean(nameProblem) || undefined}
            className="font-mono"
          />
        </label>
        <input
          ref={picker}
          type="file"
          accept=".yaml,.yml,.json,application/json,application/yaml,text/yaml"
          className="hidden"
          onChange={(event) => {
            void load(event.target.files?.[0]);
            event.target.value = "";
          }}
        />
        <Button variant="secondary" onClick={() => picker.current?.click()} disabled={pending}>
          <Upload className="h-4 w-4" />
          Upload file
        </Button>
      </div>
      {nameProblem ? <p className="-mt-2 text-xs text-rose-300">{nameProblem}</p> : null}
      <div
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cn("relative rounded-md", dragging && "ring-2 ring-primary")}
      >
        <CodeEditor
          aria-label="Contents of the new file"
          value={text}
          onChange={setText}
          placeholder={NEW_FILE_PLACEHOLDER}
          disabled={pending}
          invalid={Boolean(contentProblem)}
          className="h-[24rem]"
        />
        {dragging ? (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center rounded-md bg-canvas/80 text-sm text-primary">
            Drop a .yaml or .json file
          </div>
        ) : null}
      </div>
      {contentProblem ? <p className="-mt-2 text-xs text-rose-300">{contentProblem}</p> : null}
      <Footer hint="Paste the document, upload it, or drop a file on the editor. A document with the kind and name of one already in the range replaces it.">
        <Button
          disabled={pending || !trimmed || Boolean(nameProblem) || !text.trim() || Boolean(contentProblem)}
          onClick={() => onAdd(trimmed, text)}
        >
          <FilePlus2 className="h-4 w-4" />
          {pending ? "Adding…" : "Add file"}
        </Button>
      </Footer>
    </>
  );
}

function DeleteFiles({
  documents,
  pending,
  onDelete,
}: {
  documents: string[];
  pending: boolean;
  onDelete: (names: string[]) => void;
}) {
  const [selected, setSelected] = useState<string[]>([]);

  if (documents.length === 0) {
    return <p className="py-8 text-center text-sm text-muted">This range has no config files to delete.</p>;
  }

  function toggle(file: string, checked: boolean) {
    setSelected((current) => (checked ? [...current, file] : current.filter((item) => item !== file)));
  }

  return (
    <>
      <fieldset className="overflow-hidden rounded-lg border border-line">
        <legend className="sr-only">Config files to delete</legend>
        <div className="flex items-center justify-between border-b border-line bg-sidebar px-3 py-2 text-xs text-muted">
          <span>{selected.length > 0 ? `${selected.length} selected` : "Select the files to delete"}</span>
          <button
            type="button"
            className="hover:text-ink"
            onClick={() => setSelected(selected.length === documents.length ? [] : documents)}
          >
            {selected.length === documents.length ? "Clear" : "Select all"}
          </button>
        </div>
        <ul className="max-h-[22rem] overflow-y-auto">
          {documents.map((file) => {
            const { base, kind } = describe(file);
            const checked = selected.includes(file);
            return (
              <li key={file} className="border-t border-line first:border-t-0">
                <label
                  className={cn(
                    "flex cursor-pointer items-center gap-3 px-3 py-2.5 hover:bg-white/[0.03]",
                    checked && "bg-rose-400/[0.06]",
                  )}
                >
                  <input type="checkbox" checked={checked} onChange={(event) => toggle(file, event.target.checked)} />
                  <FileCode2 className={cn("h-3.5 w-3.5 shrink-0", checked ? "text-rose-300" : "text-muted")} />
                  <span className="min-w-0 flex-1 truncate font-mono text-xs text-ink" title={file}>
                    {base}
                  </span>
                  {kind ? (
                    <span className="shrink-0 rounded bg-white/5 px-1.5 py-0.5 text-[10px] text-muted">{kind}</span>
                  ) : null}
                </label>
              </li>
            );
          })}
        </ul>
      </fieldset>
      {selected.length > 0 ? (
        <div className="flex items-start gap-2 rounded-md border border-amber-400/30 bg-amber-400/[0.06] px-3 py-2 text-xs leading-5 text-amber-200">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>
            Deleting a server document tears down that server. Delete a server together with its binding, or the update
            is refused.
          </span>
        </div>
      ) : null}
      <Footer>
        <Button variant="danger" disabled={pending || selected.length === 0} onClick={() => onDelete(selected)}>
          <Trash2 className="h-4 w-4" />
          {pending
            ? "Deleting…"
            : selected.length === 0
              ? "Delete files"
              : `Delete ${selected.length} ${selected.length === 1 ? "file" : "files"}`}
        </Button>
      </Footer>
    </>
  );
}

function FileList({
  files,
  selected,
  onSelect,
  marker,
}: {
  files: string[];
  selected: string;
  onSelect: (file: string) => void;
  marker: (file: string) => string | null;
}) {
  return (
    <ul className="flex max-h-48 flex-col gap-0.5 overflow-y-auto rounded-lg border border-line bg-sidebar p-1.5 md:max-h-[28rem]">
      {files.map((file) => {
        const active = file === selected;
        const { base, kind } = describe(file);
        const mark = marker(file);
        return (
          <li key={file}>
            <button
              type="button"
              aria-current={active ? "true" : undefined}
              onClick={() => onSelect(file)}
              title={file}
              className={cn(
                "flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left",
                active ? "bg-primary/10 text-ink" : "text-muted hover:bg-white/5 hover:text-ink",
              )}
            >
              <FileCode2 className={cn("h-3.5 w-3.5 shrink-0", active ? "text-primary" : "text-muted")} />
              <span className="min-w-0 flex-1">
                <span className="block truncate font-mono text-xs">{base}</span>
                {kind ? <span className="block truncate text-[10px] text-muted">{kind}</span> : null}
              </span>
              {mark ? <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent" aria-label={mark} /> : null}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function Footer({ hint, children }: { hint?: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
      <p className="max-w-xl text-xs leading-5 text-muted">{hint}</p>
      <div className="flex gap-2">{children}</div>
    </div>
  );
}

/** A parse error for a .json file, so it is caught before the request. YAML is checked by the API. */
function jsonProblem(name: string, text: string): string | null {
  if (!/\.json$/i.test(name) || !text.trim()) return null;
  try {
    JSON.parse(text);
    return null;
  } catch (err) {
    return `Invalid JSON: ${err instanceof Error ? err.message : "could not parse"}`;
  }
}
