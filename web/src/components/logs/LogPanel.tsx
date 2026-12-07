import { Copy } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "@/api/client";
import type { LogChunk, LogInfo, LogListResponse } from "@/api/types";
import { Button } from "@/components/ui/Button";
import { SelectInput } from "@/components/ui/Field";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { useToast } from "@/components/ui/Toaster";
import { formatWhen } from "@/lib/format";

const POLL_MS = 1500;
const LIST_POLL_MS = 5000;
const MAX_CHARS = 2_000_000;

type Props = {
  title?: string;
  list: () => Promise<LogListResponse>;
  read: (logId: string, offset: number) => Promise<LogChunk>;
  /** Show this log, for example one a command just started. Otherwise the newest is shown. */
  selectId?: string | null;
  /** Change it to list the logs again. */
  refreshKey?: unknown;
  /** Called once when the shown log gets its closing line while it is being followed. */
  onFinished?: (chunk: LogChunk) => void;
  empty?: string;
};

export function LogPanel({ title = "Logs", list, read, selectId, refreshKey, onFinished, empty }: Props) {
  const [logs, setLogs] = useState<LogInfo[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      const result = await list();
      setLogs(result.logs);
      setListError(null);
    } catch (err) {
      setListError(err instanceof Error ? err.message : "Could not list the logs.");
    }
  }, [list]);

  useEffect(() => {
    void reload();
  }, [reload, refreshKey]);

  useEffect(() => {
    if (selectId) setChosen(selectId);
  }, [selectId]);

  const anyRunning = (logs ?? []).some((log) => !log.finished);
  useEffect(() => {
    if (!anyRunning) return;
    const timer = window.setInterval(() => void reload(), LIST_POLL_MS);
    return () => window.clearInterval(timer);
  }, [anyRunning, reload]);

  const shown = chosen ?? logs?.[0]?.id ?? null;
  const shownInfo = logs?.find((log) => log.id === shown);

  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-sm font-medium">{title}</h2>
        {logs && logs.length > 0 ? (
          <SelectInput
            className="max-w-md"
            aria-label="Choose a log"
            value={shown ?? ""}
            onChange={(event) => setChosen(event.target.value)}
          >
            {selectId && !logs.some((log) => log.id === selectId) ? <option value={selectId}>{selectId}</option> : null}
            {logs.map((log) => (
              <option key={log.id} value={log.id}>
                {describe(log)}
              </option>
            ))}
          </SelectInput>
        ) : null}
      </div>
      {listError ? <p className="text-sm text-rose-300">{listError}</p> : null}
      {logs && logs.length === 0 && !shown ? (
        <p className="text-sm text-muted">{empty ?? "No command has written a log yet."}</p>
      ) : null}
      {shown ? (
        <LogViewer
          key={shown}
          logId={shown}
          subject={shownInfo?.subject}
          read={read}
          onFinished={(chunk) => {
            void reload();
            onFinished?.(chunk);
          }}
        />
      ) : null}
    </section>
  );
}

function describe(log: LogInfo): string {
  const when = log.started_at ? formatWhen(log.started_at) : log.id;
  const state = log.finished ? (log.status ?? "finished") : "running";
  return `${log.action} · ${when} · ${state.replaceAll("_", " ")}`;
}

function LogViewer({
  logId,
  subject,
  read,
  onFinished,
}: {
  logId: string;
  subject?: string;
  read: (logId: string, offset: number) => Promise<LogChunk>;
  onFinished: (chunk: LogChunk) => void;
}) {
  const toast = useToast();
  const [text, setText] = useState("");
  const [state, setState] = useState<{ finished: boolean; status: string | null; error: string | null } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const box = useRef<HTMLPreElement>(null);
  const follow = useRef(true);
  const finishedCallback = useRef(onFinished);
  finishedCallback.current = onFinished;

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    let offset = 0;
    let sawRunning = false;

    async function poll() {
      try {
        const chunk = await read(logId, offset);
        if (cancelled) return;
        offset = chunk.offset;
        if (chunk.text) setText((current) => trim(current + chunk.text));
        setState({ finished: chunk.finished, status: chunk.status, error: chunk.error });
        setProblem(null);
        if (!chunk.finished) sawRunning = true;
        const more = chunk.offset < chunk.size;
        if (chunk.finished && !more) {
          if (sawRunning) finishedCallback.current(chunk);
          return;
        }
        timer = window.setTimeout(() => void poll(), more ? 0 : POLL_MS);
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 404) {
          setProblem("This log is no longer available. A destroyed range is removed together with its logs.");
          return;
        }
        setProblem(err instanceof Error ? err.message : "Could not read the log.");
        timer = window.setTimeout(() => void poll(), POLL_MS * 2);
      }
    }

    void poll();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [logId, read]);

  useEffect(() => {
    const element = box.current;
    if (element && follow.current) element.scrollTop = element.scrollHeight;
  }, [text]);

  function onScroll() {
    const element = box.current;
    if (!element) return;
    follow.current = element.scrollHeight - element.scrollTop - element.clientHeight < 40;
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      toast({ title: "Copied log" });
    } catch {
      toast({ title: "Could not copy", tone: "error" });
    }
  }

  const running = state !== null && !state.finished;
  return (
    <div className="rounded-lg border border-line bg-card p-3">
      <div className="mb-2 flex flex-wrap items-center gap-3">
        {state ? <StatusBadge state={running ? "running" : (state.status ?? "finished")} /> : null}
        {subject ? <span className="text-sm text-muted">{subject}</span> : null}
        {running ? <span className="text-xs text-muted">Following live output.</span> : null}
        <Button size="sm" variant="ghost" className="ml-auto" onClick={() => void copy()} disabled={!text}>
          <Copy className="h-3.5 w-3.5" />
          Copy
        </Button>
      </div>
      {state?.error ? <p className="mb-2 text-sm text-rose-300">{state.error}</p> : null}
      {problem ? <p className="mb-2 text-sm text-amber-300">{problem}</p> : null}
      <pre
        ref={box}
        onScroll={onScroll}
        className="max-h-[32rem] min-h-[8rem] overflow-auto whitespace-pre-wrap break-all rounded-md bg-canvas p-3 font-mono text-xs leading-5"
      >
        {text || (problem ? "" : "Waiting for output…")}
      </pre>
    </div>
  );
}

function trim(text: string): string {
  if (text.length <= MAX_CHARS) return text;
  const cut = text.indexOf("\n", text.length - MAX_CHARS);
  return `… earlier output trimmed …\n${text.slice(cut + 1)}`;
}
