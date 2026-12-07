import {
  Check,
  CloudUpload,
  FileArchive,
  FolderOpen,
  Globe2,
  HardDrive,
  Loader2,
  MonitorCog,
  Pause,
  Play,
  Search,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { useEffect, useRef, useState, type DragEvent, type FormEvent, type ReactNode } from "react";

import { deleteImage, listImageLogs, listImages, readImageLog } from "@/api/client";
import type { ImageView, LogChunk, UploadAccepted } from "@/api/types";
import { LogPanel } from "@/components/logs/LogPanel";
import { Button } from "@/components/ui/Button";
import { CopyText } from "@/components/ui/CopyButton";
import { DataTable } from "@/components/ui/DataTable";
import { Field, TextInput } from "@/components/ui/Field";
import { Modal } from "@/components/ui/Modal";
import { Notice } from "@/components/ui/Notice";
import { Page } from "@/components/ui/Page";
import { Stat } from "@/components/ui/Stat";
import { EmptyState } from "@/components/ui/StateMessage";
import { Tab, TabCount, TabList, TabPanel, Tabs } from "@/components/ui/Tabs";
import { useToast } from "@/components/ui/Toaster";
import { Tooltip } from "@/components/ui/Tooltip";
import { useAsync } from "@/hooks/useAsync";
import { useImageTransfer, type ImageSettings, type TransferState } from "@/hooks/useImageTransfer";
import { cn } from "@/lib/cn";
import { formatRelative, formatWhen } from "@/lib/format";

const REGIONS = [
  "westeurope",
  "northeurope",
  "germanywestcentral",
  "uksouth",
  "francecentral",
  "swedencentral",
  "eastus",
  "eastus2",
  "westus2",
  "westus3",
  "centralus",
  "canadacentral",
  "australiaeast",
  "southeastasia",
  "japaneast",
];

export function ImagesPage() {
  const images = useAsync(() => listImages(), []);
  const toast = useToast();
  const [tab, setTab] = useState("images");
  const [uploadOpen, setUploadOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [followLog, setFollowLog] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<ImageView | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  function onStarted(accepted: UploadAccepted) {
    setFollowLog(accepted.log_id);
    toast({ title: "Image upload started", description: "Follow it under Activity." });
  }
  const transfer = useImageTransfer(onStarted);
  const busy = ["reading", "sending", "starting"].includes(transfer.state.phase);

  // A transfer in progress is lost when the page closes; ask first.
  useEffect(() => {
    if (transfer.state.phase !== "sending") return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [transfer.state.phase]);

  const list = images.data?.images ?? [];
  const needle = query.trim().toLowerCase();
  const rows = list.filter((image) =>
    `${image.name} ${image.region} ${image.os_type} ${image.image_id}`.toLowerCase().includes(needle),
  );
  const regions = new Set(list.map((image) => image.region));
  const windows = list.filter((image) => image.os_type === "Windows").length;

  function onLogFinished(chunk: LogChunk) {
    const ok = chunk.status === "succeeded";
    toast({
      title: ok ? "Image command finished" : "Image command failed",
      description: chunk.error ?? undefined,
      tone: ok ? undefined : "error",
    });
    void images.reload();
  }

  async function onDelete() {
    if (!pendingDelete) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      const accepted = await deleteImage(pendingDelete.name);
      setFollowLog(accepted.log_id);
      setTab("activity");
      toast({ title: "Delete started", description: accepted.name });
      setPendingDelete(null);
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : "Could not delete the image.");
    } finally {
      setDeleting(false);
    }
  }

  const showUpload = uploadOpen || transfer.state.phase !== "idle";

  return (
    <Page
      title="Images"
      description="Azure managed images built from VHD files. Templates reference them by name."
      actions={
        !showUpload ? (
          <Button onClick={() => setUploadOpen(true)}>
            <Upload className="h-4 w-4" />
            Upload image
          </Button>
        ) : null
      }
    >
      {showUpload ? (
        <UploadPanel
          transfer={transfer}
          busy={busy}
          onClose={() => {
            transfer.reset();
            setUploadOpen(false);
          }}
          onViewLog={() => setTab("activity")}
        />
      ) : null}

      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat icon={<HardDrive className="h-4 w-4" />} label="Images" value={images.data ? list.length : "—"} />
        <Stat
          icon={<Globe2 className="h-4 w-4" />}
          label="Regions"
          value={images.data ? regions.size : "—"}
          hint={regions.size ? [...regions].slice(0, 3).join(", ") : undefined}
        />
        <Stat icon={<MonitorCog className="h-4 w-4" />} label="Windows" value={images.data ? windows : "—"} />
        <Stat icon={<MonitorCog className="h-4 w-4" />} label="Linux" value={images.data ? list.length - windows : "—"} />
      </dl>

      <Tabs value={tab} onValueChange={setTab}>
        <TabList>
          <Tab value="images">
            Images
            {images.data ? <TabCount>{list.length}</TabCount> : null}
          </Tab>
          <Tab value="activity">Activity</Tab>
        </TabList>

        <TabPanel value="images" className="gap-4">
          {images.data?.error ? (
            <Notice title="Image list" tone="warning">
              {images.data.error}
            </Notice>
          ) : null}
          {images.error ? (
            <Notice title="Images are unavailable" tone="error">
              <p>{images.error}</p>
              <Button className="mt-3" variant="secondary" onClick={images.reload}>
                Retry
              </Button>
            </Notice>
          ) : null}

          {images.loading && !images.data ? (
            <div className="h-40 animate-pulse rounded-lg border border-line bg-card" />
          ) : list.length === 0 && !images.data?.error ? (
            <EmptyState
              title="No images yet"
              action={
                !showUpload ? (
                  <Button onClick={() => setUploadOpen(true)}>
                    <Upload className="h-4 w-4" />
                    Upload image
                  </Button>
                ) : null
              }
            >
              Upload a VHD to create an Azure managed image.
            </EmptyState>
          ) : list.length > 0 ? (
            <>
              <label className="flex h-9 items-center gap-2 rounded-md border border-line bg-card px-3 focus-within:border-primary">
                <Search className="h-4 w-4 shrink-0 text-muted" />
                <input
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="Filter by name, region, OS, or id"
                  aria-label="Filter images"
                  className="min-w-0 flex-1 bg-transparent text-sm text-ink placeholder:text-muted focus:outline-none"
                />
              </label>
              <DataTable
                rows={rows}
                rowKey={(row) => row.image_id || row.name}
                empty="No images match."
                columns={[
                  {
                    id: "name",
                    header: "Image",
                    sortValue: (row) => row.name,
                    cell: (row) => (
                      <div className="flex items-center gap-2.5">
                        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-line bg-canvas text-muted">
                          <HardDrive className="h-3.5 w-3.5" />
                        </span>
                        <div className="min-w-0">
                          <p className="truncate font-medium">{row.name}</p>
                          <p className="truncate text-xs text-muted">{row.source}</p>
                        </div>
                      </div>
                    ),
                  },
                  {
                    id: "os",
                    header: "OS",
                    sortValue: (row) => `${row.os_type} ${row.generation}`,
                    cell: (row) => (
                      <span className="inline-flex items-center gap-1.5">
                        <span
                          className={cn(
                            "rounded px-1.5 py-0.5 text-[11px] font-medium",
                            row.os_type === "Windows" ? "bg-sky-400/10 text-sky-300" : "bg-amber-400/10 text-amber-300",
                          )}
                        >
                          {row.os_type}
                        </span>
                        <span className="rounded bg-white/5 px-1.5 py-0.5 text-[11px] text-muted">{row.generation}</span>
                      </span>
                    ),
                  },
                  { id: "region", header: "Region", sortValue: (row) => row.region, cell: (row) => row.region },
                  {
                    id: "image",
                    header: "Image id",
                    sortValue: (row) => row.image_id,
                    cell: (row) => <CopyText value={row.image_id} label="image id" className="max-w-[16rem]" />,
                  },
                  {
                    id: "uploaded",
                    header: "Uploaded",
                    sortValue: (row) => row.uploaded_at,
                    cell: (row) => (
                      <Tooltip content={formatWhen(row.uploaded_at)}>
                        <span className="text-muted">{formatRelative(row.uploaded_at)}</span>
                      </Tooltip>
                    ),
                  },
                  {
                    id: "actions",
                    header: "",
                    cell: (row) => (
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`Delete ${row.name}`}
                        title="Delete"
                        className="hover:text-rose-300"
                        onClick={() => {
                          setDeleteError(null);
                          setPendingDelete(row);
                        }}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    ),
                  },
                ]}
              />
            </>
          ) : null}
        </TabPanel>

        <TabPanel value="activity" keepMounted>
          <LogPanel
            title="Image logs"
            list={listImageLogs}
            read={readImageLog}
            selectId={followLog}
            refreshKey={followLog}
            onFinished={onLogFinished}
            empty="No upload or delete has written a log yet."
          />
        </TabPanel>
      </Tabs>

      <Modal
        open={pendingDelete !== null}
        onOpenChange={(open) => {
          if (!open) {
            setPendingDelete(null);
            setDeleteError(null);
          }
        }}
        title={pendingDelete ? `Delete ${pendingDelete.name}?` : "Delete image"}
        description="This deletes the managed image and the Azure resource group created for it. Ranges that use it can no longer be built."
      >
        {deleteError ? <p className="mb-3 text-sm text-rose-300">{deleteError}</p> : null}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setPendingDelete(null)}>
            Cancel
          </Button>
          <Button variant="danger" disabled={deleting} onClick={() => void onDelete()}>
            <Trash2 className="h-4 w-4" />
            {deleting ? "Starting…" : "Delete image"}
          </Button>
        </div>
      </Modal>
    </Page>
  );
}

function UploadPanel({
  transfer,
  busy,
  onClose,
  onViewLog,
}: {
  transfer: ReturnType<typeof useImageTransfer>;
  busy: boolean;
  onClose: () => void;
  onViewLog: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [settings, setSettings] = useState<ImageSettings>({ region: "", os_type: "Linux", generation: "V1" });
  const [dragging, setDragging] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const { state } = transfer;
  const active = state.phase !== "idle";

  function pick(next: File | undefined) {
    if (!next) return;
    setFile(next);
    // The file name often says which OS the image is.
    if (/win/i.test(next.name)) setSettings((current) => ({ ...current, os_type: "Windows" }));
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    pick(event.dataTransfer.files[0]);
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (file) void transfer.start(file, { ...settings, region: settings.region.trim() });
  }

  const canSubmit = settings.region.trim() !== "" && file !== null;

  return (
    <section className="rounded-lg border border-line bg-card">
      <header className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div className="flex items-start gap-2.5">
          <CloudUpload className="mt-0.5 h-4 w-4 text-primary" />
          <div>
            <h2 className="text-sm font-medium text-ink">Upload an image</h2>
            <p className="mt-0.5 text-xs leading-5 text-muted">
              Choose a .vhd or .vhd.bz2. It is sent to the API server, which then creates the Azure managed image from
              it.
            </p>
          </div>
        </div>
        {!busy ? (
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-md p-1 text-muted hover:bg-white/5 hover:text-ink"
          >
            <X className="h-4 w-4" />
          </button>
        ) : null}
      </header>

      {active ? (
        <TransferView state={state} transfer={transfer} onViewLog={onViewLog} onClose={onClose} />
      ) : (
        <form onSubmit={onSubmit} className="flex flex-col gap-5 p-4">
          <div
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
            className={cn(
              "flex flex-col items-center justify-center gap-3 rounded-lg border border-dashed px-6 py-8 text-center",
              dragging ? "border-primary bg-primary/[0.06]" : "border-line bg-canvas",
            )}
          >
            <input
              ref={picker}
              type="file"
              accept=".vhd,.bz2"
              className="hidden"
              onChange={(event) => {
                pick(event.target.files?.[0]);
                event.target.value = "";
              }}
            />
            {file ? (
              <div className="flex w-full max-w-md items-center gap-3 rounded-md border border-line bg-card px-3 py-2.5 text-left">
                <FileArchive className="h-5 w-5 shrink-0 text-primary" />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-mono text-sm text-ink">{file.name}</p>
                  <p className="text-xs text-muted">{formatBytes(file.size)}</p>
                </div>
                <Button size="sm" variant="ghost" onClick={() => picker.current?.click()}>
                  Change
                </Button>
              </div>
            ) : (
              <>
                <span className="flex h-11 w-11 items-center justify-center rounded-full border border-line bg-card text-primary">
                  <Upload className="h-5 w-5" />
                </span>
                <div>
                  <p className="text-sm font-medium text-ink">Drop a VHD here, or choose one</p>
                  <p className="mt-1 text-xs text-muted">.vhd or .vhd.bz2 · several GB is fine</p>
                </div>
                <Button variant="secondary" onClick={() => picker.current?.click()}>
                  <FolderOpen className="h-4 w-4" />
                  Choose file
                </Button>
              </>
            )}
          </div>

          <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_auto_auto]">
            <Field label="Azure region" hint="Where the managed image is created.">
              <TextInput
                value={settings.region}
                onChange={(event) => setSettings({ ...settings, region: event.target.value })}
                placeholder="westeurope"
                list="azure-regions"
                spellCheck={false}
              />
              <datalist id="azure-regions">
                {REGIONS.map((region) => (
                  <option key={region} value={region} />
                ))}
              </datalist>
            </Field>
            <Choice
              label="OS"
              value={settings.os_type}
              options={["Linux", "Windows"] as const}
              onChange={(os_type) => setSettings({ ...settings, os_type })}
            />
            <Choice
              label="Generation"
              value={settings.generation}
              options={["V1", "V2"] as const}
              onChange={(generation) => setSettings({ ...settings, generation })}
            />
          </div>

          <div className="flex flex-wrap items-center justify-end gap-3 border-t border-line pt-4">
            <Button type="submit" disabled={!canSubmit}>
              <CloudUpload className="h-4 w-4" />
              Upload image
            </Button>
          </div>
        </form>
      )}
    </section>
  );
}

function TransferView({
  state,
  transfer,
  onViewLog,
  onClose,
}: {
  state: TransferState;
  transfer: ReturnType<typeof useImageTransfer>;
  onViewLog: () => void;
  onClose: () => void;
}) {
  if (state.phase === "idle") return null;
  const file = state.file;
  const received = state.phase === "sending" || state.phase === "paused" ? state.received : state.phase === "error" ? (state.received ?? 0) : 0;
  const size = file?.size ?? 0;
  const percent = size > 0 ? Math.min(100, (received / size) * 100) : 0;
  const rate = state.phase === "sending" ? state.rate : null;
  const eta = rate && rate > 0 ? (size - received) / rate : null;

  return (
    <div className="flex flex-col gap-4 p-4">
      {file ? (
        <div className="flex items-center gap-3">
          <FileArchive className="h-5 w-5 shrink-0 text-primary" />
          <div className="min-w-0 flex-1">
            <p className="truncate font-mono text-sm text-ink">{file.name}</p>
            <p className="text-xs text-muted">{formatBytes(file.size)}</p>
          </div>
        </div>
      ) : null}

      <ol className="flex flex-col gap-2 text-sm">
        <StepLine status={state.phase === "reading" ? "active" : "done"} label="Read a fingerprint of the file" />
        <StepLine
          status={
            state.phase === "reading"
              ? "todo"
              : state.phase === "sending"
                ? "active"
                : state.phase === "paused"
                  ? "paused"
                  : state.phase === "error"
                    ? "error"
                    : "done"
          }
          label={state.phase === "paused" ? "Send to the API server · paused" : "Send to the API server"}
        />
        <StepLine
          status={state.phase === "starting" ? "active" : state.phase === "done" ? "done" : "todo"}
          label="Start the image upload to Azure"
        />
      </ol>

      {state.phase === "sending" || state.phase === "paused" || (state.phase === "error" && state.uploadId) ? (
        <div className="flex flex-col gap-1.5">
          <div
            className="h-2 overflow-hidden rounded-full bg-white/5"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(percent)}
            aria-label="Transfer progress"
          >
            <div
              className={cn(
                "h-full rounded-full transition-[width] duration-300",
                state.phase === "error" ? "bg-rose-400" : state.phase === "paused" ? "bg-amber-400" : "bg-primary",
              )}
              style={{ width: `${percent}%` }}
            />
          </div>
          <div className="flex flex-wrap justify-between gap-2 text-xs tabular-nums text-muted">
            <span>
              {formatBytes(received)} of {formatBytes(size)} · {percent.toFixed(1)}%
            </span>
            <span>
              {rate ? `${formatBytes(rate)}/s` : ""}
              {eta !== null ? ` · ${formatDuration(eta)} left` : ""}
            </span>
          </div>
        </div>
      ) : null}

      {state.phase === "error" ? (
        <Notice title="Upload stopped" tone="error">
          {state.message}
        </Notice>
      ) : null}
      {state.phase === "done" ? (
        <Notice title="Image upload started" tone="success">
          Azure is creating the managed image. This can take a while for a large or compressed VHD.
        </Notice>
      ) : null}

      <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line pt-4">
        {state.phase === "sending" ? (
          <>
            <span className="mr-auto text-xs text-muted">Keep this page open while the file is sent.</span>
            <Button variant="secondary" onClick={transfer.pause}>
              <Pause className="h-4 w-4" />
              Pause
            </Button>
            <Button variant="ghost" onClick={() => void transfer.cancel()}>
              Cancel
            </Button>
          </>
        ) : null}
        {state.phase === "paused" || (state.phase === "error" && state.uploadId) ? (
          <>
            <Button variant="ghost" onClick={() => void transfer.cancel()}>
              Discard
            </Button>
            <Button onClick={() => void transfer.resume()}>
              <Play className="h-4 w-4" />
              Resume
            </Button>
          </>
        ) : null}
        {state.phase === "error" && !state.uploadId ? (
          <Button variant="secondary" onClick={transfer.reset}>
            Try again
          </Button>
        ) : null}
        {state.phase === "done" ? (
          <>
            <Button variant="ghost" onClick={onClose}>
              Close
            </Button>
            <Button
              onClick={() => {
                onViewLog();
                onClose();
              }}
            >
              View progress
            </Button>
          </>
        ) : null}
      </div>
    </div>
  );
}

function StepLine({
  status,
  label,
}: {
  status: "todo" | "active" | "done" | "paused" | "error";
  label: string;
}) {
  const icon: Record<typeof status, ReactNode> = {
    todo: <span className="h-2 w-2 rounded-full bg-white/15" />,
    active: <Loader2 className="h-4 w-4 animate-spin text-primary" />,
    done: <Check className="h-4 w-4 text-primary" />,
    paused: <Pause className="h-3.5 w-3.5 text-amber-300" />,
    error: <X className="h-4 w-4 text-rose-300" />,
  };
  return (
    <li className="flex items-start gap-2.5">
      <span className="flex h-5 w-5 shrink-0 items-center justify-center">{icon[status]}</span>
      <span className="min-w-0">
        <span className={cn(status === "todo" ? "text-muted" : "text-ink")}>{label}</span>
      </span>
    </li>
  );
}

function Choice<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: readonly T[];
  onChange: (value: T) => void;
}) {
  return (
    <div>
      <span className="mb-1.5 block text-sm text-ink">{label}</span>
      <div role="radiogroup" aria-label={label} className="flex h-[38px] gap-1 rounded-md border border-line bg-canvas p-0.5">
        {options.map((option) => (
          <button
            key={option}
            type="button"
            role="radio"
            aria-checked={value === option}
            onClick={() => onChange(option)}
            className={cn(
              "rounded px-3 text-sm",
              value === option ? "bg-white/10 font-medium text-ink" : "text-muted hover:text-ink",
            )}
          >
            {option}
          </button>
        ))}
      </div>
    </div>
  );
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value >= 100 ? 0 : 1)} ${units[unit]}`;
}

function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds)) return "";
  if (seconds < 60) return `${Math.ceil(seconds)} s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}
