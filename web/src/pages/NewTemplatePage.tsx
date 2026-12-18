import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import {
  AlertCircle,
  Check,
  ChevronDown,
  Copy,
  FileCode2,
  FilePlus2,
  Layers,
  Loader2,
  Save,
  Terminal,
  Trash2,
  Upload,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type DragEvent, type FormEvent, type ReactNode } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { createTemplate, getTemplate, listTemplates } from "@/api/client";
import type { TemplateSummary } from "@/api/types";
import { ProviderBadge, TemplatePicker } from "@/components/ranges/TemplatePicker";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { CodeEditor } from "@/components/ui/CodeEditor";
import { controlClass } from "@/components/ui/Field";
import { Modal } from "@/components/ui/Modal";
import { Notice } from "@/components/ui/Notice";
import { Page } from "@/components/ui/Page";
import { useToast } from "@/components/ui/Toaster";
import { cn } from "@/lib/cn";
import { templateHref } from "@/lib/format";
import { templateFileSet } from "@/lib/templateFiles";

const TEMPLATE_NAME = /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/;
const CONFIG_FILE = /\.(ya?ml|json)$/i;
const MAX_FILE_BYTES = 1024 * 1024;
const EXAMPLE_TEMPLATE = "aws/ar_aws_splunk_minimal";
const KINDS = ["Network", "NetworkBinding", "Server", "ServerBinding"] as const;

type Draft = { id: number; name: string; content: string };

let nextId = 1;
const draft = (name: string, content: string): Draft => ({ id: nextId++, name, content });

export function NewTemplatePage() {
  const navigate = useNavigate();
  const toast = useToast();
  const [params] = useSearchParams();
  const [name, setName] = useState("");
  const [nameTouched, setNameTouched] = useState(false);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  // Links of the copied template; kept when it is saved under a new name.
  const [references, setReferences] = useState<string[]>([]);
  const [files, setFiles] = useState<Draft[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [source, setSource] = useState<TemplateSummary | null>(null);
  const [templates, setTemplates] = useState<TemplateSummary[]>([]);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [loadingSource, setLoadingSource] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [saved, setSaved] = useState(false);
  const upload = useRef<HTMLInputElement>(null);

  useEffect(() => {
    listTemplates()
      .then((result) => setTemplates(result.templates))
      .catch(() => setTemplates([]));
  }, []);

  // /templates/new?from=<name> starts from a copy of that template.
  const from = params.get("from");
  useEffect(() => {
    if (from) void copyFrom(from);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [from]);

  // Ask before leaving with work that is not saved.
  const dirty = files.length > 0 && !saved;
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const problems = useMemo(() => fileProblems(files), [files]);
  const kinds = useMemo(() => countKinds(files), [files]);
  const configs = files.filter((file) => isConfig(file.name));
  const scripts = files.filter((file) => !isConfig(file.name));
  const selected = files.find((file) => file.id === selectedId) ?? files[0] ?? null;
  const trimmedName = name.trim().toLowerCase();
  const nameError = !trimmedName
    ? "Give the template a name."
    : TEMPLATE_NAME.test(trimmedName)
      ? null
      : "Use lowercase letters, digits, and hyphens, up to 63 characters. Start and end with a letter or digit.";
  const blocking =
    nameError ?? (configs.length === 0 ? "Add at least one config file." : problems.size > 0 ? "Fix the files marked in red." : null);

  async function copyFrom(templateName: string) {
    if (files.length > 0 && !window.confirm("Replace the current files with the files of this template?")) return;
    setPickerOpen(false);
    setLoadingSource(true);
    setError(null);
    try {
      const detail = await getTemplate(templateName);
      const { documents, scripts: startup } = templateFileSet(detail);
      const next = [
        ...Object.entries(documents).map(([file, content]) => draft(file, content)),
        ...Object.entries(startup).map(([file, content]) => draft(file, content)),
      ];
      setFiles(next);
      setSelectedId(next[0]?.id ?? null);
      setSource(detail);
      if (!name.trim()) setName(suggestName(detail.name));
      if (!description.trim() && detail.info?.description) setDescription(detail.info.description);
      setReferences(detail.info?.references ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Could not load ${templateName}.`);
    } finally {
      setLoadingSource(false);
    }
  }

  function addFile(file: Draft) {
    setFiles((current) => [...current, file]);
    setSelectedId(file.id);
  }

  async function addExample(kind: (typeof KINDS)[number]) {
    try {
      const detail = await getTemplate(EXAMPLE_TEMPLATE);
      const { documents } = templateFileSet(detail);
      const entry = Object.entries(documents).find(([, content]) => kindsIn(content).includes(kind));
      if (!entry) throw new Error(`${EXAMPLE_TEMPLATE} has no ${kind}.`);
      addFile(draft(uniqueName(entry[0], files), entry[1]));
    } catch (err) {
      setError(err instanceof Error ? err.message : `Could not load an example ${kind}.`);
    }
  }

  async function addUploads(list: FileList | File[]) {
    const skipped: string[] = [];
    const added: Draft[] = [];
    for (const file of Array.from(list)) {
      if (file.size > MAX_FILE_BYTES) {
        skipped.push(file.name);
        continue;
      }
      added.push(draft(file.name, await file.text()));
    }
    if (added.length > 0) {
      setFiles((current) => {
        // A file with the same name replaces the one already in the list.
        const names = new Set(added.map((file) => file.name));
        return [...current.filter((file) => !names.has(file.name)), ...added];
      });
      setSelectedId(added[0].id);
    }
    if (skipped.length > 0) setError(`Skipped ${skipped.join(", ")}: files over 1 MiB are not config files.`);
  }

  function update(id: number, partial: Partial<Draft>) {
    setFiles((current) => current.map((file) => (file.id === id ? { ...file, ...partial } : file)));
  }

  function remove(id: number) {
    const index = files.findIndex((file) => file.id === id);
    const next = files.filter((file) => file.id !== id);
    setFiles(next);
    setSelectedId(next[Math.min(index, next.length - 1)]?.id ?? null);
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setNameTouched(true);
    if (blocking) {
      setError(blocking);
      return;
    }
    setPending(true);
    setError(null);
    try {
      const documentFiles = Object.fromEntries(configs.map((file) => [file.name.trim(), file.content]));
      const startup = Object.fromEntries(scripts.map((file) => [file.name.trim(), file.content]));
      const result = await createTemplate(trimmedName, documentFiles, startup, {
        title: title.trim(),
        description: description.trim(),
        references,
      });
      setSaved(true);
      toast({ title: "Template saved", description: result.name });
      navigate(templateHref(result.name));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the template.");
    } finally {
      setPending(false);
    }
  }

  return (
    <Page
      title="Save a template"
      back={{ to: "/templates", label: "Templates" }}
      description="Store a range config on this machine under a name. Build a range from it by picking the name."
    >
      <form onSubmit={onSubmit} className="flex flex-col gap-6">
        <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <Card title="Template" icon={<Layers className="h-4 w-4" />} bodyClassName="flex flex-col gap-5 p-4">
            <label className="block">
              <span className="mb-1.5 block text-sm font-medium text-ink">Name</span>
              <input
                value={name}
                onChange={(event) => setName(event.target.value)}
                onBlur={() => setNameTouched(true)}
                placeholder="splunk-windows-lab"
                autoCapitalize="off"
                spellCheck={false}
                aria-invalid={nameTouched && nameError ? true : undefined}
                className={cn(controlClass, "h-10 font-mono", nameTouched && nameError && "border-rose-400/60")}
              />
              <span className={cn("mt-1.5 block text-xs", nameTouched && nameError ? "text-rose-300" : "text-muted")}>
                {nameTouched && nameError
                  ? nameError
                  : "Lowercase letters, digits, and hyphens. The name must not be taken yet."}
              </span>
            </label>

            <div className="grid gap-5 sm:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
              <label className="block">
                <span className="mb-1.5 block text-sm font-medium text-ink">
                  Display name <span className="font-normal text-muted">(optional)</span>
                </span>
                <input
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  placeholder={trimmedName || "Splunk and Windows lab"}
                  maxLength={120}
                  className={cn(controlClass, "h-10")}
                />
              </label>
              <label className="block">
                <span className="mb-1.5 block text-sm font-medium text-ink">
                  Description <span className="font-normal text-muted">(optional)</span>
                </span>
                <textarea
                  value={description}
                  onChange={(event) => setDescription(event.target.value)}
                  placeholder="What the lab is for and what it contains"
                  rows={2}
                  className={cn(controlClass, "min-h-10 resize-y py-2")}
                />
              </label>
            </div>
            <p className="-mt-3 text-xs text-muted">Stored in template.yaml with a new id and today's date.</p>

            <div>
              <span className="mb-1.5 block text-sm font-medium text-ink">Start from</span>
              {source ? (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-canvas px-3 py-2.5">
                  <div className="flex min-w-0 items-center gap-2">
                    <Copy className="h-4 w-4 shrink-0 text-muted" />
                    <span className="text-sm text-muted">Copy of</span>
                    <span className="truncate font-mono text-sm text-ink">{source.name}</span>
                    <ProviderBadge provider={source.provider} />
                  </div>
                  <Button variant="ghost" size="sm" onClick={() => setPickerOpen(true)}>
                    Change
                  </Button>
                </div>
              ) : (
                <div className="grid gap-2 sm:grid-cols-2">
                  <SourceOption
                    icon={<Copy className="h-4 w-4" />}
                    title="Copy a template"
                    text="Start from the files of a shipped or saved template, then change them."
                    onClick={() => setPickerOpen(true)}
                    busy={loadingSource}
                  />
                  <SourceOption
                    icon={<Upload className="h-4 w-4" />}
                    title="Upload files"
                    text="Pick the .yaml or .json files of a range config, and any startup scripts."
                    onClick={() => upload.current?.click()}
                  />
                </div>
              )}
            </div>
          </Card>

          <Checklist kinds={kinds} configs={configs.length} scripts={scripts.length} />
        </div>

        {error ? (
          <Notice title="Cannot save yet" tone="error">
            {error}
          </Notice>
        ) : null}

        <input
          ref={upload}
          type="file"
          multiple
          className="hidden"
          onChange={(event) => {
            if (event.target.files) void addUploads(event.target.files);
            event.target.value = "";
          }}
        />

        <FilesCard
          onDropFiles={addUploads}
          actions={
            <div className="flex items-center gap-2">
              <Button variant="secondary" size="sm" onClick={() => upload.current?.click()}>
                <Upload className="h-3.5 w-3.5" />
                Upload
              </Button>
              <NewFileMenu
                onExample={addExample}
                onEmpty={() => addFile(draft(uniqueName("new.yaml", files), ""))}
                onScript={() => addFile(draft(uniqueName("setup.ps1", files), ""))}
              />
            </div>
          }
        >
          {files.length === 0 ? (
            <EmptyFiles
              loading={loadingSource}
              onCopy={() => setPickerOpen(true)}
              onUpload={() => upload.current?.click()}
              onEmpty={() => addFile(draft("ar.network.yaml", ""))}
            />
          ) : (
            <div className="grid min-h-[34rem] md:grid-cols-[16rem_minmax(0,1fr)]">
              <nav aria-label="Template files" className="flex flex-col gap-4 border-b border-line p-3 md:border-b-0 md:border-r">
                <FileGroup
                  title="Config files"
                  icon={<FileCode2 className="h-3.5 w-3.5" />}
                  files={configs}
                  selectedId={selected?.id ?? null}
                  problems={problems}
                  onSelect={setSelectedId}
                  empty="No config files yet."
                />
                <FileGroup
                  title="Startup scripts"
                  icon={<Terminal className="h-3.5 w-3.5" />}
                  files={scripts}
                  selectedId={selected?.id ?? null}
                  problems={problems}
                  onSelect={setSelectedId}
                  empty="Optional. Stored in user_data/."
                />
              </nav>
              {selected ? (
                <FileEditor
                  key={selected.id}
                  file={selected}
                  problem={problems.get(selected.id) ?? null}
                  onChange={(partial) => update(selected.id, partial)}
                  onRemove={() => remove(selected.id)}
                />
              ) : null}
            </div>
          )}
        </FilesCard>

        <div className="sticky bottom-0 -mx-1 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-card/95 px-4 py-3 backdrop-blur">
          <p className={cn("flex items-center gap-2 text-sm", blocking ? "text-muted" : "text-primary")}>
            {blocking ? <AlertCircle className="h-4 w-4" /> : <Check className="h-4 w-4" />}
            {blocking ?? `Ready to save ${configs.length} config file${configs.length === 1 ? "" : "s"}.`}
          </p>
          <Button type="submit" disabled={pending}>
            {pending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {pending ? "Saving…" : "Save template"}
          </Button>
        </div>
      </form>

      <Modal
        open={pickerOpen}
        onOpenChange={setPickerOpen}
        title="Copy a template"
        description="Its config files and startup scripts are copied into the editor. The original stays unchanged."
        size="xl"
      >
        <div className="mt-4">
          <TemplatePicker templates={templates} value={source?.name ?? ""} onChange={(picked) => void copyFrom(picked)} />
        </div>
      </Modal>
    </Page>
  );
}

function SourceOption({
  icon,
  title,
  text,
  onClick,
  busy,
}: {
  icon: ReactNode;
  title: string;
  text: string;
  onClick: () => void;
  busy?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={busy}
      className="flex items-start gap-3 rounded-lg border border-line bg-canvas p-3 text-left hover:border-white/20 hover:bg-white/[0.02] disabled:opacity-60"
    >
      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-md border border-line bg-card text-primary">
        {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : icon}
      </span>
      <span>
        <span className="block text-sm font-medium text-ink">{title}</span>
        <span className="mt-0.5 block text-xs leading-5 text-muted">{text}</span>
      </span>
    </button>
  );
}

function Checklist({ kinds, configs, scripts }: { kinds: Record<string, number>; configs: number; scripts: number }) {
  return (
    <Card
      title="Contents"
      icon={<Check className="h-4 w-4" />}
      description="Read from your files. The API checks the whole config when you save."
      bodyClassName="p-4"
    >
      <ul className="flex flex-col gap-2.5">
        {KINDS.map((kind) => {
          const count = kinds[kind] ?? 0;
          return (
            <li key={kind} className="flex items-center justify-between gap-3 text-sm">
              <span className="flex items-center gap-2">
                <span
                  className={cn(
                    "grid h-5 w-5 place-items-center rounded-full border",
                    count > 0 ? "border-primary/40 bg-primary/15 text-primary" : "border-line text-muted",
                  )}
                >
                  {count > 0 ? <Check className="h-3 w-3" strokeWidth={3} /> : null}
                </span>
                <span className={count > 0 ? "text-ink" : "text-muted"}>{kind}</span>
              </span>
              <span className="font-mono text-xs text-muted">{count}</span>
            </li>
          );
        })}
      </ul>
      <div className="mt-4 flex justify-between border-t border-line pt-3 text-xs text-muted">
        <span>
          {configs} config file{configs === 1 ? "" : "s"}
        </span>
        <span>
          {scripts} startup script{scripts === 1 ? "" : "s"}
        </span>
      </div>
    </Card>
  );
}

function FilesCard({
  actions,
  onDropFiles,
  children,
}: {
  actions: ReactNode;
  onDropFiles: (files: File[]) => void;
  children: ReactNode;
}) {
  const [over, setOver] = useState(false);
  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setOver(false);
    if (event.dataTransfer.files.length > 0) onDropFiles(Array.from(event.dataTransfer.files));
  }
  return (
    <div
      onDragOver={(event) => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false);
      }}
      onDrop={onDrop}
      className="relative"
    >
      <Card
        title="Files"
        icon={<FileCode2 className="h-4 w-4" />}
        description="Config files end in .yaml, .yml, or .json. Any other file is a startup script. Drop files here to add them."
        actions={actions}
      >
        {children}
      </Card>
      {over ? (
        <div className="pointer-events-none absolute inset-0 grid place-items-center rounded-lg border-2 border-dashed border-primary bg-canvas/80 text-sm font-medium text-primary">
          Drop to add the files
        </div>
      ) : null}
    </div>
  );
}

const itemClass =
  "flex cursor-pointer select-none items-start gap-2.5 rounded px-2 py-1.5 text-sm text-ink outline-none data-[highlighted]:bg-white/5";

function NewFileMenu({
  onExample,
  onEmpty,
  onScript,
}: {
  onExample: (kind: (typeof KINDS)[number]) => void;
  onEmpty: () => void;
  onScript: () => void;
}) {
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <Button size="sm">
          <FilePlus2 className="h-3.5 w-3.5" />
          New file
          <ChevronDown className="h-3.5 w-3.5" />
        </Button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content align="end" sideOffset={6} className="z-50 w-72 rounded-md border border-line bg-card p-1">
          <DropdownMenu.Item className={itemClass} onSelect={onEmpty}>
            <FileCode2 className="mt-0.5 h-4 w-4 text-muted" />
            <span>
              Empty config file
              <span className="block text-xs text-muted">YAML or JSON</span>
            </span>
          </DropdownMenu.Item>
          <DropdownMenu.Item className={itemClass} onSelect={onScript}>
            <Terminal className="mt-0.5 h-4 w-4 text-muted" />
            <span>
              Startup script
              <span className="block text-xs text-muted">PowerShell, shell, or any other file</span>
            </span>
          </DropdownMenu.Item>
          <DropdownMenu.Separator className="my-1 h-px bg-line" />
          <DropdownMenu.Label className="px-2 py-1 text-[11px] uppercase tracking-wide text-muted">
            Example from {EXAMPLE_TEMPLATE}
          </DropdownMenu.Label>
          {KINDS.map((kind) => (
            <DropdownMenu.Item key={kind} className={itemClass} onSelect={() => onExample(kind)}>
              <span className="mt-0.5 h-4 w-4" />
              {kind}
            </DropdownMenu.Item>
          ))}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

function FileGroup({
  title,
  icon,
  files,
  selectedId,
  problems,
  onSelect,
  empty,
}: {
  title: string;
  icon: ReactNode;
  files: Draft[];
  selectedId: number | null;
  problems: Map<number, string>;
  onSelect: (id: number) => void;
  empty: string;
}) {
  return (
    <div>
      <p className="mb-1.5 flex items-center gap-1.5 px-2 text-[11px] font-medium uppercase tracking-wide text-muted">
        {icon}
        {title}
        <span className="ml-auto font-mono normal-case">{files.length}</span>
      </p>
      {files.length === 0 ? (
        <p className="px-2 text-xs text-muted/70">{empty}</p>
      ) : (
        <ul className="flex flex-col gap-0.5">
          {files.map((file) => {
            const active = file.id === selectedId;
            const problem = problems.get(file.id);
            const kinds = isConfig(file.name) ? kindsIn(file.content) : [];
            return (
              <li key={file.id}>
                <button
                  type="button"
                  onClick={() => onSelect(file.id)}
                  aria-current={active || undefined}
                  className={cn(
                    "flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left",
                    active ? "bg-white/[0.07] text-ink" : "text-muted hover:bg-white/[0.03] hover:text-ink",
                  )}
                >
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-mono text-xs">{file.name || "untitled"}</span>
                    {kinds.length > 0 ? (
                      <span className="block truncate text-[11px] text-muted">{kinds.join(", ")}</span>
                    ) : null}
                  </span>
                  {problem ? (
                    <AlertCircle className="h-3.5 w-3.5 shrink-0 text-rose-300" aria-label="Has a problem" />
                  ) : null}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function FileEditor({
  file,
  problem,
  onChange,
  onRemove,
}: {
  file: Draft;
  problem: string | null;
  onChange: (partial: Partial<Draft>) => void;
  onRemove: () => void;
}) {
  const config = isConfig(file.name);
  const lines = file.content ? file.content.replace(/\n$/, "").split("\n").length : 0;
  return (
    <div className="flex min-w-0 flex-col gap-3 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex min-w-0 flex-1 items-center gap-2">
          <span className="sr-only">File name</span>
          {config ? <FileCode2 className="h-4 w-4 shrink-0 text-muted" /> : <Terminal className="h-4 w-4 shrink-0 text-muted" />}
          <input
            value={file.name}
            onChange={(event) => onChange({ name: event.target.value })}
            spellCheck={false}
            autoCapitalize="off"
            aria-label="File name"
            className={cn(controlClass, "h-8 min-w-0 flex-1 font-mono text-xs")}
          />
        </label>
        <span className="rounded bg-white/5 px-2 py-1 text-[11px] text-muted">
          {config ? (/\.json$/i.test(file.name) ? "JSON config" : "YAML config") : "Startup script"}
        </span>
        <Button variant="ghost" size="sm" onClick={onRemove} aria-label={`Remove ${file.name || "file"}`}>
          <Trash2 className="h-3.5 w-3.5" />
          Remove
        </Button>
      </div>
      <CodeEditor
        value={file.content}
        onChange={(content) => onChange({ content })}
        invalid={Boolean(problem)}
        aria-label={`Contents of ${file.name || "file"}`}
        placeholder={config ? "apiVersion: v0.1\nkind: Server\nmetadata:\n  name: splunk\nspec:\n  …" : "# Runs when the server starts"}
        className="min-h-[28rem] flex-1"
      />
      <p className={cn("flex items-center gap-1.5 text-xs", problem ? "text-rose-300" : "text-muted")}>
        {problem ? <AlertCircle className="h-3.5 w-3.5" /> : null}
        {problem ??
          `${lines} line${lines === 1 ? "" : "s"}${config ? " · Several documents in one file are fine, separated by ---" : " · Stored as user_data/" + file.name.trim()}`}
      </p>
    </div>
  );
}

function EmptyFiles({
  loading,
  onCopy,
  onUpload,
  onEmpty,
}: {
  loading: boolean;
  onCopy: () => void;
  onUpload: () => void;
  onEmpty: () => void;
}) {
  if (loading) {
    return (
      <div className="flex min-h-[20rem] items-center justify-center gap-2 text-sm text-muted">
        <Loader2 className="h-4 w-4 animate-spin" />
        Loading the template files…
      </div>
    );
  }
  return (
    <div className="flex min-h-[20rem] flex-col items-center justify-center gap-4 px-6 py-10 text-center">
      <span className="grid h-12 w-12 place-items-center rounded-full border border-dashed border-line text-muted">
        <FilePlus2 className="h-5 w-5" />
      </span>
      <div>
        <p className="text-sm font-medium text-ink">No files yet</p>
        <p className="mt-1 max-w-md text-sm text-muted">
          A template is a set of Network, NetworkBinding, Server, and ServerBinding documents. Drop files here, upload
          them, or start from a copy of a template.
        </p>
      </div>
      <div className="flex flex-wrap justify-center gap-2">
        <Button onClick={onCopy}>
          <Copy className="h-4 w-4" />
          Copy a template
        </Button>
        <Button variant="secondary" onClick={onUpload}>
          <Upload className="h-4 w-4" />
          Upload files
        </Button>
        <Button variant="ghost" onClick={onEmpty}>
          Write from scratch
        </Button>
      </div>
    </div>
  );
}

function isConfig(name: string): boolean {
  return CONFIG_FILE.test(name.trim());
}

/** The document kinds a config file declares: `kind:` lines in YAML, `kind` fields in JSON. */
function kindsIn(content: string): string[] {
  const found = [...content.matchAll(/^\s*"?kind"?\s*:\s*["']?([A-Za-z]+)/gm)].map((match) => match[1]);
  return [...new Set(found)];
}

function countKinds(files: Draft[]): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const file of files) {
    if (!isConfig(file.name)) continue;
    for (const match of file.content.matchAll(/^\s*"?kind"?\s*:\s*["']?([A-Za-z]+)/gm)) {
      counts[match[1]] = (counts[match[1]] ?? 0) + 1;
    }
  }
  return counts;
}

/** What is wrong with each file, by draft id. YAML itself is checked by the API on save. */
function fileProblems(files: Draft[]): Map<number, string> {
  const problems = new Map<number, string>();
  const seen = new Map<string, number>();
  for (const file of files) {
    const name = file.name.trim();
    seen.set(name, (seen.get(name) ?? 0) + 1);
  }
  for (const file of files) {
    const name = file.name.trim();
    let problem: string | null = null;
    if (!name) problem = "Name the file.";
    else if (/[/\\]/.test(name)) problem = "File names cannot contain a slash.";
    else if (name.startsWith(".")) problem = "File names cannot start with a dot.";
    else if (!/\.[^.]+$/.test(name)) problem = "Add an extension, for example .yaml or .ps1.";
    else if ((seen.get(name) ?? 0) > 1) problem = "Another file has the same name.";
    else if (isConfig(name) && !file.content.trim()) problem = "The config file is empty.";
    else if (/\.json$/i.test(name)) {
      try {
        JSON.parse(file.content);
      } catch (err) {
        problem = `Not valid JSON: ${err instanceof Error ? err.message : "parse error"}`;
      }
    }
    if (problem) problems.set(file.id, problem);
  }
  return problems;
}

function uniqueName(name: string, files: Draft[]): string {
  const taken = new Set(files.map((file) => file.name.trim()));
  if (!taken.has(name)) return name;
  const dot = name.indexOf(".");
  const base = dot > 0 ? name.slice(0, dot) : name;
  const rest = dot > 0 ? name.slice(dot) : "";
  for (let n = 2; ; n += 1) if (!taken.has(`${base}-${n}${rest}`)) return `${base}-${n}${rest}`;
}

/** "aws/ar_aws_splunk_minimal" → "ar-aws-splunk-minimal-copy". */
function suggestName(templateName: string): string {
  const base = (templateName.split("/").pop() ?? templateName).toLowerCase().replace(/[^a-z0-9]+/g, "-");
  return `${base.replace(/^-+|-+$/g, "").slice(0, 58)}-copy`;
}
