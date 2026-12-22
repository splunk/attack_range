import { Download, FileDown, Loader2 } from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";

import { exportSplunkEvents } from "@/api/client";
import type { ServerView, SplunkExportResult } from "@/api/types";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { CopyButton } from "@/components/ui/CopyButton";
import { Field, SelectInput, TextArea, TextInput } from "@/components/ui/Field";
import { Notice } from "@/components/ui/Notice";
import { useToast } from "@/components/ui/Toaster";

const MAX_RESULTS = 50000;
const PREVIEW_EVENTS = 20;

/** Servers that publish a Splunk service, the ones the export can search. */
function splunkServers(servers: ServerView[]): ServerView[] {
  return servers.filter((server) => (server.services ?? []).some((service) => /splunk/i.test(service.name)));
}

/** Search the range's Splunk server and download the raw text of the events it finds. */
export function ExportSection({
  rangeId,
  rangeName,
  servers,
  canExport,
  needsVpn,
}: {
  rangeId: string;
  rangeName: string;
  servers: ServerView[];
  /** The range is built, build failed, or running a simulation. */
  canExport: boolean;
  /** Splunk is reached through the WireGuard tunnel. */
  needsVpn: boolean;
}) {
  const toast = useToast();
  const candidates = useMemo(() => splunkServers(servers), [servers]);
  const [server, setServer] = useState("");
  const [search, setSearch] = useState("index=* ");
  const [earliest, setEarliest] = useState("-24h");
  const [latest, setLatest] = useState("now");
  const [maxResults, setMaxResults] = useState("1000");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SplunkExportResult | null>(null);

  const chosen = server || candidates[0]?.name || "";
  const limit = Number(maxResults);
  const limitError =
    !Number.isInteger(limit) || limit < 1 || limit > MAX_RESULTS ? `Enter a whole number from 1 to ${MAX_RESULTS}.` : undefined;
  const noSplunk = candidates.length === 0;
  const disabled = !canExport || noSplunk || pending || !search.trim() || Boolean(limitError);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (disabled) return;
    setPending(true);
    setError(null);
    try {
      const exported = await exportSplunkEvents(rangeId, {
        search: search.trim(),
        earliest_time: earliest.trim() || "-24h",
        latest_time: latest.trim() || "now",
        max_results: limit,
        server: chosen || undefined,
      });
      setResult(exported);
      toast({ title: "Export finished", description: `${exported.event_count} event(s) from ${exported.server}.` });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not export the events.");
    } finally {
      setPending(false);
    }
  }

  function download() {
    if (!result) return;
    const blob = new Blob([result.events.join("\n") + (result.events.length ? "\n" : "")], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${rangeName}-splunk-export-${result.event_count}-events.log`;
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="flex flex-col gap-6">
      <Card
        icon={<FileDown className="h-4 w-4" />}
        title="Export raw events"
        description={
          <>
            Runs a search on the range's Splunk server through its management API (port 8089) and returns the raw text
            of each event.{needsVpn ? " The range VPN must be connected." : ""}
          </>
        }
      >
        <form className="flex flex-col gap-5" onSubmit={(event) => void onSubmit(event)} noValidate>
          {error ? (
            <Notice title="Could not export the events" tone="error">
              {error}
            </Notice>
          ) : null}
          {!canExport ? (
            <Notice title="The range is not ready" tone="warning">
              Events can be exported once the range is built or build failed.
            </Notice>
          ) : noSplunk ? (
            <Notice title="No Splunk server" tone="warning">
              None of the range's servers declares a Splunk service.
            </Notice>
          ) : null}

          {candidates.length > 1 ? (
            <Field label="Splunk server">
              <SelectInput value={chosen} onChange={(event) => setServer(event.target.value)}>
                {candidates.map((candidate) => (
                  <option key={candidate.name} value={candidate.name}>
                    {candidate.name}
                    {candidate.private_ip ? ` (${candidate.private_ip})` : ""}
                  </option>
                ))}
              </SelectInput>
            </Field>
          ) : null}

          <Field
            label="Search (SPL)"
            hint="A leading search command is added unless the query starts with search or a pipe."
          >
            <TextArea
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="index=win sourcetype=XmlWinEventLog:Microsoft-Windows-Sysmon/Operational"
              className="min-h-24"
              spellCheck={false}
              autoComplete="off"
            />
          </Field>

          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Earliest time" hint="For example -1h, -24h, or -7d@d.">
              <TextInput
                value={earliest}
                onChange={(event) => setEarliest(event.target.value)}
                placeholder="-24h"
                className="font-mono"
                spellCheck={false}
              />
            </Field>
            <Field label="Latest time">
              <TextInput
                value={latest}
                onChange={(event) => setLatest(event.target.value)}
                placeholder="now"
                className="font-mono"
                spellCheck={false}
              />
            </Field>
            <Field label="Max events" error={limitError}>
              <TextInput
                type="number"
                min={1}
                max={MAX_RESULTS}
                value={maxResults}
                onChange={(event) => setMaxResults(event.target.value)}
              />
            </Field>
          </div>

          <div className="flex justify-end">
            <Button type="submit" disabled={disabled}>
              {pending ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileDown className="h-4 w-4" />}
              {pending ? "Exporting…" : "Export events"}
            </Button>
          </div>
        </form>
      </Card>

      {result ? <ExportResult result={result} onDownload={download} /> : null}
    </div>
  );
}

function ExportResult({ result, onDownload }: { result: SplunkExportResult; onDownload: () => void }) {
  const preview = result.events.slice(0, PREVIEW_EVENTS).join("\n");
  return (
    <Card
      title={`${result.event_count} event${result.event_count === 1 ? "" : "s"} exported`}
      description={
        <>
          <span className="font-mono">{result.search}</span> · {result.earliest_time} → {result.latest_time} · {result.server} (
          {result.splunk_host})
        </>
      }
      actions={
        <>
          {result.events.length > 0 ? <CopyButton value={result.events.join("\n")} label="raw events" /> : null}
          <Button size="sm" onClick={onDownload} disabled={result.events.length === 0}>
            <Download className="h-3.5 w-3.5" />
            Download raw logs
          </Button>
        </>
      }
    >
      {result.truncated ? (
        <div className="mb-3">
          <Notice title="Export stopped at the limit" tone="warning">
            The search matched at least {result.max_results} events. Narrow the search or raise Max events to get more.
          </Notice>
        </div>
      ) : null}
      {result.events.length === 0 ? (
        <p className="text-sm text-muted">The search returned no events in this time range.</p>
      ) : (
        <>
          <p className="mb-2 text-xs text-muted">
            {result.events.length > PREVIEW_EVENTS
              ? `First ${PREVIEW_EVENTS} of ${result.events.length} events`
              : `${result.events.length} event${result.events.length === 1 ? "" : "s"}`}
          </p>
          <pre className="max-h-[28rem] overflow-auto whitespace-pre-wrap break-all rounded-md border border-line bg-canvas p-3 font-mono text-xs text-ink">
            {preview}
          </pre>
        </>
      )}
    </Card>
  );
}
