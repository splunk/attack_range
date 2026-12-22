import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  ChevronDown,
  Clock,
  Crosshair,
  FileText,
  GitBranch,
  Loader2,
  Play,
  Plus,
  Search,
  Server,
  Timer,
  Trash2,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";

import { getSimulation, listSimulations, readRangeLog, startSimulation } from "@/api/client";
import type {
  ServerView,
  SimulationIssueView,
  SimulationOutcome,
  SimulationPhaseView,
  SimulationResultView,
  SimulationTestView,
  SimulationView,
} from "@/api/types";
import { AtomicExplorer } from "@/components/atomics/AtomicExplorer";
import { AtomicTestPicker, TechniqueSummary, platformLabel, runsOn, useAtomicTechnique } from "@/components/atomics/AtomicTechnique";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { CopyButton, CopyText } from "@/components/ui/CopyButton";
import { Field, SelectInput, TextInput } from "@/components/ui/Field";
import { Modal } from "@/components/ui/Modal";
import { Notice } from "@/components/ui/Notice";
import { EmptyState } from "@/components/ui/StateMessage";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { useToast } from "@/components/ui/Toaster";
import { Tooltip } from "@/components/ui/Tooltip";
import { cn } from "@/lib/cn";
import { formatRelative, formatWhen } from "@/lib/format";

const TECHNIQUE = /^T\d{4}(\.\d{3})?$/i;
const ARG_NAME = /^[A-Za-z0-9_]{1,64}$/;
const BRANCH = /^[A-Za-z0-9._-]{1,100}$/;
const DEFAULT_REPOSITORY = "https://github.com/redcanaryco/atomic-red-team";
const LIST_POLL_MS = 3000;
const DETAIL_POLL_MS = 2000;
const LOG_POLL_MS = 1500;
const MAX_LOG_CHARS = 400_000;

/** The simulations of a range, polled while one is running. The page uses it for the tab badge too. */
export function useSimulations(rangeId: string) {
  const [simulations, setSimulations] = useState<SimulationView[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      const result = await listSimulations(rangeId);
      setSimulations(result.simulations);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not list the simulations.");
    }
  }, [rangeId]);

  useEffect(() => {
    setSimulations(null);
    void reload();
  }, [reload]);

  const running = (simulations ?? []).filter((simulation) => simulation.status === "running").length;
  useEffect(() => {
    if (running === 0) return;
    const timer = window.setInterval(() => void reload(), LIST_POLL_MS);
    return () => window.clearInterval(timer);
  }, [running, reload]);

  return { simulations, error, running, reload };
}

type ArgRow = { id: number; name: string; value: string };

/** Run Atomic Red Team on a server of the range and read how each atomic test went. */
export function AdversarySimulationSection({
  rangeId,
  servers,
  simulations,
  listError,
  canRun,
  needsVpn,
  onReload,
  onViewLog,
}: {
  rangeId: string;
  servers: ServerView[];
  simulations: SimulationView[] | null;
  listError: string | null;
  /** The range is built, build failed, or already running a simulation. */
  canRun: boolean;
  /** Servers are reached through the WireGuard tunnel. */
  needsVpn: boolean;
  onReload: () => Promise<void>;
  onViewLog: (logId: string) => void;
}) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const shownId = selectedId ?? simulations?.[0]?.id ?? null;

  return (
    <div className="flex flex-col gap-6">
      <SimulationForm
        rangeId={rangeId}
        servers={servers}
        simulations={simulations ?? []}
        canRun={canRun}
        needsVpn={needsVpn}
        onStarted={(simulation) => {
          setSelectedId(simulation.id);
          void onReload();
        }}
      />
      {listError ? (
        <Notice title="Could not list the simulations" tone="warning">
          {listError}
        </Notice>
      ) : null}
      {simulations === null ? null : simulations.length === 0 ? (
        <EmptyState title="No simulations yet">
          Run a MITRE ATT&CK technique or a single atomic test above. Its results, and the output of every atomic
          test, appear here.
        </EmptyState>
      ) : (
        <div className="grid gap-6 xl:grid-cols-[20rem_minmax(0,1fr)]">
          <SimulationList simulations={simulations} selectedId={shownId} onSelect={setSelectedId} />
          {shownId ? (
            <SimulationDetail
              key={shownId}
              rangeId={rangeId}
              simulationId={shownId}
              brief={simulations.find((simulation) => simulation.id === shownId) ?? null}
              onFinished={() => void onReload()}
              onViewLog={onViewLog}
            />
          ) : null}
        </div>
      )}
    </div>
  );
}

function SimulationForm({
  rangeId,
  servers,
  simulations,
  canRun,
  needsVpn,
  onStarted,
}: {
  rangeId: string;
  servers: ServerView[];
  simulations: SimulationView[];
  canRun: boolean;
  needsVpn: boolean;
  onStarted: (simulation: SimulationView) => void;
}) {
  const toast = useToast();
  const targets = useMemo(() => servers.filter((server) => server.private_ip), [servers]);
  const [server, setServer] = useState("");
  const [technique, setTechnique] = useState("");
  const [repository, setRepository] = useState("");
  const [branch, setBranch] = useState("");
  const [args, setArgs] = useState<ArgRow[]>([]);
  const [advanced, setAdvanced] = useState(false);
  const [browsing, setBrowsing] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const nextArg = useRef(1);

  useEffect(() => {
    if (!targets.some((target) => target.name === server)) setServer(targets[0]?.name ?? "");
  }, [targets, server]);

  const platform = targets.find((target) => target.name === server)?.platform;
  const techniqueValue = technique.trim().toUpperCase();
  const techniqueError = techniqueValue && !TECHNIQUE.test(techniqueValue) ? "Use an id such as T1059 or T1059.003." : undefined;
  const branchError = branch.trim() && !BRANCH.test(branch.trim()) ? "Letters, digits, '.', '_' and '-' only. No '/'." : undefined;
  const repositoryError = repositoryProblem(repository.trim());
  const catalog = useAtomicTechnique(
    techniqueValue && !techniqueError ? techniqueValue : "",
    repositoryError ? "" : repository.trim(),
    branchError ? "" : branch.trim(),
  );

  // Every test that can run on the target server is chosen when the technique or the server changes.
  useEffect(() => {
    const tests = catalog.technique?.tests ?? [];
    setSelected(new Set(tests.filter((test) => runsOn(test, platform)).map((test) => test.guid)));
  }, [catalog.technique, platform]);

  const tests = catalog.technique?.tests ?? [];
  const chosen = tests.filter((test) => selected.has(test.guid));
  const argErrors = args.map((row) => (row.name.trim() && !ARG_NAME.test(row.name.trim()) ? "Name: letters, digits and '_' only." : undefined));
  const duplicate = duplicateName(args);
  const argumentNames = useMemo(
    () => [...new Map(chosen.flatMap((test) => test.input_arguments).map((argument) => [argument.name, argument])).values()],
    [chosen],
  );
  const busy = simulations.some((simulation) => simulation.server === server && simulation.status === "running");
  // When GitHub cannot be read, the technique can still run with all of its tests.
  const runAll = Boolean(catalog.error) && !catalog.notFound;
  const ready = runAll || chosen.length > 0;
  const invalid = !techniqueValue || Boolean(techniqueError || branchError || repositoryError || duplicate) || argErrors.some(Boolean);
  const disabled = !canRun || !server || busy || pending || invalid || !ready || catalog.loading;

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (disabled) return;
    setPending(true);
    setError(null);
    const inputArgs = Object.fromEntries(args.filter((row) => row.name.trim()).map((row) => [row.name.trim(), row.value]));
    try {
      const simulation = await startSimulation(rangeId, {
        server,
        technique: techniqueValue,
        guids: runAll ? undefined : chosen.map((test) => test.guid),
        repository: repository.trim() || undefined,
        branch: branch.trim() || undefined,
        input_args: inputArgs,
      });
      toast({ title: "Simulation started", description: `${simulationLabel(simulation)} is running on ${server}.` });
      onStarted(simulation);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start the simulation.");
    } finally {
      setPending(false);
    }
  }

  const runLabel = runAll
    ? `Run every test of ${techniqueValue}`
    : chosen.length > 0
      ? `Run ${chosen.length} atomic ${chosen.length === 1 ? "test" : "tests"}`
      : "Run simulation";

  return (
    <Card
      icon={<Crosshair className="h-4 w-4" />}
      title="Run Atomic Red Team"
      description="Pick a MITRE ATT&CK technique, then choose which of its atomic tests run. Prerequisites run first and cleanup runs after each test."
    >
      <form className="flex flex-col gap-5" onSubmit={(event) => void onSubmit(event)} noValidate>
        {error ? (
          <Notice title="Could not start the simulation" tone="error">
            {error}
          </Notice>
        ) : null}
        {!canRun ? (
          <Notice title="The range is not ready" tone="warning">
            Simulations run once the range is built or build failed.
          </Notice>
        ) : targets.length === 0 ? (
          <Notice title="No server has an address yet" tone="warning">
            Build the range to give its servers addresses.
          </Notice>
        ) : null}

        <div className="grid gap-4 md:grid-cols-[minmax(0,16rem)_minmax(0,1fr)]">
          <Field
            label="Target server"
            hint={busy ? "A simulation is already running on this server." : platform ? `${platformLabel(platform)} server` : undefined}
          >
            <SelectInput value={server} onChange={(event) => setServer(event.target.value)} disabled={targets.length === 0}>
              {targets.map((target) => (
                <option key={target.name} value={target.name}>
                  {target.name} ({target.private_ip})
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field
            label="MITRE ATT&CK technique"
            hint="Enter an id, or browse the techniques that have atomic tests."
            error={techniqueError}
          >
            <div className="flex gap-2">
              <div className="relative min-w-0 flex-1">
                <TextInput
                  value={technique}
                  onChange={(event) => setTechnique(event.target.value)}
                  placeholder="T1059.003"
                  className="pr-9 font-mono"
                  autoComplete="off"
                  spellCheck={false}
                />
                {catalog.loading ? <Loader2 className="absolute right-3 top-2.5 h-4 w-4 animate-spin text-muted" /> : null}
              </div>
              <Button variant="secondary" onClick={() => setBrowsing(true)}>
                <Search className="h-4 w-4" />
                Browse
              </Button>
            </div>
          </Field>
        </div>

        {catalog.error ? (
          <Notice title={catalog.notFound ? "No atomic tests" : "Could not read the atomic tests"} tone={catalog.notFound ? "warning" : "error"}>
            {catalog.error}
            {runAll ? " You can still run every atomic test of the technique." : ""}
          </Notice>
        ) : null}

        {catalog.technique ? (
          <>
            <TechniqueSummary technique={catalog.technique} />
            <AtomicTestPicker
              tests={tests}
              platform={platform}
              selected={selected}
              onChange={setSelected}
            />
          </>
        ) : null}

        <div className="rounded-md border border-line">
          <button
            type="button"
            className="flex w-full items-center justify-between gap-3 px-3 py-2.5 text-left text-sm text-ink hover:bg-white/[0.03]"
            onClick={() => setAdvanced((current) => !current)}
            aria-expanded={advanced}
          >
            <span className="flex items-center gap-2">
              Optional settings
              <span className="text-xs text-muted">
                {[
                  repository.trim() || branch.trim() ? "custom source" : null,
                  args.filter((row) => row.name.trim()).length > 0
                    ? `${args.filter((row) => row.name.trim()).length} input argument(s)`
                    : null,
                ]
                  .filter(Boolean)
                  .join(" · ") || "repository, branch, input arguments"}
              </span>
            </span>
            <ChevronDown className={cn("h-4 w-4 text-muted transition-transform", advanced && "rotate-180")} />
          </button>
          {advanced ? (
            <div className="flex flex-col gap-4 border-t border-line p-3">
              <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,14rem)]">
                <Field
                  label="Atomic Red Team repository"
                  hint="A GitHub fork must keep the name atomic-red-team. The tests above are read from it, and the server reinstalls its atomics folder from it."
                  error={repositoryError}
                >
                  <TextInput
                    value={repository}
                    onChange={(event) => setRepository(event.target.value)}
                    placeholder={DEFAULT_REPOSITORY}
                    autoComplete="off"
                    spellCheck={false}
                  />
                </Field>
                <Field label="Branch" error={branchError}>
                  <TextInput
                    value={branch}
                    onChange={(event) => setBranch(event.target.value)}
                    placeholder="master"
                    className="font-mono"
                    autoComplete="off"
                    spellCheck={false}
                  />
                </Field>
              </div>
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <p className="text-sm text-ink">Input arguments</p>
                    <p className="text-xs text-muted">
                      Override the input_arguments of the chosen tests, passed to Invoke-AtomicTest -InputArgs.
                    </p>
                  </div>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => setArgs((rows) => [...rows, { id: nextArg.current++, name: "", value: "" }])}
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Add argument
                  </Button>
                </div>
                <datalist id="atomic-argument-names">
                  {argumentNames.map((argument) => (
                    <option key={argument.name} value={argument.name}>
                      {argument.description}
                    </option>
                  ))}
                </datalist>
                {args.map((row, index) => {
                  const known = argumentNames.find((argument) => argument.name === row.name.trim());
                  return (
                    <div key={row.id} className="grid grid-cols-[minmax(0,14rem)_minmax(0,1fr)_auto] items-start gap-2">
                      <div>
                        <TextInput
                          aria-label="Argument name"
                          value={row.name}
                          placeholder={argumentNames[0]?.name ?? "output_file"}
                          list="atomic-argument-names"
                          className="font-mono"
                          spellCheck={false}
                          onChange={(event) =>
                            setArgs((rows) => rows.map((item) => (item.id === row.id ? { ...item, name: event.target.value } : item)))
                          }
                        />
                        {argErrors[index] || (duplicate && row.name.trim() === duplicate) ? (
                          <span className="mt-1 block text-xs text-rose-300">{argErrors[index] ?? "Used twice."}</span>
                        ) : null}
                      </div>
                      <div>
                        <TextInput
                          aria-label="Argument value"
                          value={row.value}
                          placeholder={known?.default || "value"}
                          className="font-mono"
                          spellCheck={false}
                          onChange={(event) =>
                            setArgs((rows) => rows.map((item) => (item.id === row.id ? { ...item, value: event.target.value } : item)))
                          }
                        />
                        {known?.description ? <span className="mt-1 block text-xs text-muted">{known.description}</span> : null}
                      </div>
                      <Button
                        variant="ghost"
                        aria-label="Remove argument"
                        onClick={() => setArgs((rows) => rows.filter((item) => item.id !== row.id))}
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </div>
                  );
                })}
              </div>
            </div>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="flex items-center gap-1.5 text-xs text-muted">
            <Timer className="h-3.5 w-3.5" />
            Each atomic test stops after 5 minutes.
            {needsVpn ? " Keep the WireGuard tunnel connected: the server is reached through it." : ""}
          </p>
          <Button type="submit" disabled={disabled}>
            {pending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
            {pending ? "Starting…" : runLabel}
          </Button>
        </div>
      </form>
      <Modal
        open={browsing}
        onOpenChange={setBrowsing}
        size="xl"
        title="Explore atomics"
        description={`Techniques with Atomic Red Team tests${platform ? `, filtered to ${platformLabel(platform)} for ${server}` : ""}. Pick one to run.`}
      >
        <AtomicExplorer
          repository={repositoryError ? "" : repository.trim()}
          branch={branchError ? "" : branch.trim()}
          platform={platform}
          useLabel="Use in simulation"
          onUse={(picked) => {
            setTechnique(picked);
            setBrowsing(false);
          }}
        />
      </Modal>
    </Card>
  );
}

function SimulationList({
  simulations,
  selectedId,
  onSelect,
}: {
  simulations: SimulationView[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <Card title="Runs" description={`${simulations.length} on this range`} bodyClassName="p-0" className="self-start">
      <ul className="max-h-[36rem] overflow-y-auto">
        {simulations.map((simulation) => (
          <li key={simulation.id} className="border-t border-line first:border-t-0">
            <button
              type="button"
              onClick={() => onSelect(simulation.id)}
              className={cn(
                "flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-white/[0.03]",
                simulation.id === selectedId && "bg-primary/[0.06]",
              )}
              aria-current={simulation.id === selectedId}
            >
              <StatusIcon status={simulation.status} onlyErrors={onlyOutputErrors(simulation)} />
              <div className="min-w-0 flex-1">
                <p className="truncate font-mono text-sm text-ink">{simulationLabel(simulation)}</p>
                <p className="mt-0.5 flex items-center gap-1.5 truncate text-xs text-muted">
                  <Server className="h-3 w-3 shrink-0" />
                  {simulation.server}
                  <span aria-hidden="true">·</span>
                  <Tooltip content={formatWhen(simulation.created_at)}>
                    <span>{formatRelative(simulation.created_at)}</span>
                  </Tooltip>
                </p>
              </div>
              {simulation.summary && simulation.summary.tests > 0 ? (
                <Tooltip content={`${simulation.summary.succeeded} of ${simulation.summary.tests} atomic tests succeeded`}>
                  <span
                    className={cn(
                      "shrink-0 rounded-full bg-white/5 px-1.5 font-mono text-[11px] leading-5 text-muted",
                      simulation.summary.succeeded === simulation.summary.tests && "text-emerald-300",
                    )}
                  >
                    {simulation.summary.succeeded}/{simulation.summary.tests}
                  </span>
                </Tooltip>
              ) : null}
            </button>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function SimulationDetail({
  rangeId,
  simulationId,
  brief,
  onFinished,
  onViewLog,
}: {
  rangeId: string;
  simulationId: string;
  brief: SimulationView | null;
  onFinished: () => void;
  onViewLog: (logId: string) => void;
}) {
  const [simulation, setSimulation] = useState<SimulationView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const wasRunning = useRef(false);
  const finished = useRef(onFinished);
  finished.current = onFinished;

  const load = useCallback(async () => {
    try {
      const next = await getSimulation(rangeId, simulationId);
      setSimulation(next);
      setError(null);
      if (wasRunning.current && next.status !== "running") finished.current();
      wasRunning.current = next.status === "running";
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load the simulation.");
    }
  }, [rangeId, simulationId]);

  useEffect(() => {
    void load();
  }, [load]);

  const shown = simulation ?? brief;
  const running = shown?.status === "running";
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => void load(), DETAIL_POLL_MS);
    return () => window.clearInterval(timer);
  }, [running, load]);

  // The list noticed the run ended before this panel polled again.
  useEffect(() => {
    if (brief && simulation && brief.status !== simulation.status) void load();
  }, [brief, simulation, load]);

  if (!shown) {
    return error ? (
      <Notice title="Could not load the simulation" tone="error">
        {error}
      </Notice>
    ) : (
      <p className="text-sm text-muted">Loading simulation…</p>
    );
  }

  const summary = shown.summary;
  const args = Object.entries(shown.input_args ?? {});
  return (
    <section className="flex min-w-0 flex-col gap-4">
      <div className="rounded-lg border border-line bg-card p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-mono text-base font-semibold text-ink">{simulationLabel(shown)}</h2>
              <StatusBadge state={shown.status} />
            </div>
            <dl className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-muted">
              <Meta icon={<Server className="h-3.5 w-3.5" />}>{shown.server}</Meta>
              <Meta icon={<GitBranch className="h-3.5 w-3.5" />}>
                <a href={shown.repository} target="_blank" rel="noreferrer" className="hover:text-ink hover:underline">
                  {shown.repository_owner}/atomic-red-team
                </a>
                @{shown.branch}
              </Meta>
              <Meta icon={<Clock className="h-3.5 w-3.5" />}>
                <Tooltip content={formatWhen(shown.created_at)}>
                  <span>
                    Started {formatRelative(shown.created_at)}
                    {shown.finished_at ? `, took ${elapsed(shown.created_at, shown.finished_at)}` : ""}
                  </span>
                </Tooltip>
              </Meta>
              <Meta icon={<Timer className="h-3.5 w-3.5" />}>{Math.round(shown.timeout_seconds / 60)} min timeout</Meta>
            </dl>
            <p className="mt-2 text-xs text-muted">
              {shown.guids?.length
                ? `${shown.guids.length} selected atomic ${shown.guids.length === 1 ? "test" : "tests"}`
                : "Every atomic test of the technique"}
            </p>
            {args.length > 0 ? (
              <ul className="mt-2 flex flex-wrap gap-1.5">
                {args.map(([name, value]) => (
                  <li key={name} className="rounded bg-white/5 px-1.5 py-0.5 font-mono text-xs text-ink">
                    <span className="text-muted">{name}=</span>
                    {value}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
          <Button size="sm" variant="secondary" onClick={() => onViewLog(shown.log_id)}>
            <FileText className="h-3.5 w-3.5" />
            Ansible log
          </Button>
        </div>

        {summary ? <SummaryTiles simulation={shown} /> : null}
      </div>

      {error ? (
        <Notice title="Could not refresh the simulation" tone="warning">
          {error}
        </Notice>
      ) : null}
      {shown.error && shown.status !== "running" ? (
        <Notice
          title={
            shown.status === "interrupted"
              ? "Interrupted"
              : onlyOutputErrors(shown)
                ? "Atomic tests printed errors"
                : "Simulation failed"
          }
          tone={onlyOutputErrors(shown) ? "warning" : "error"}
        >
          <span className="break-words font-mono text-xs">{shown.error}</span>
        </Notice>
      ) : null}

      {running ? (
        <>
          <div className="flex items-center gap-3 rounded-lg border border-blue-400/30 bg-blue-400/[0.06] px-4 py-3">
            <Loader2 className="h-4 w-4 animate-spin text-blue-300" />
            <div className="min-w-0">
              <p className="text-sm font-medium text-ink">Running on {shown.server}</p>
              <p className="text-xs text-muted">
                Installing Atomic Red Team when needed, then prerequisites, the test, and cleanup. Results appear when the
                run ends.
              </p>
            </div>
          </div>
          <LiveLog rangeId={rangeId} logId={shown.log_id} />
        </>
      ) : null}

      {(simulation?.results ?? []).map((result, index) => (
        <ResultCard key={`${result.technique}-${result.guid}-${index}`} result={result} />
      ))}
    </section>
  );
}

function ResultCard({ result }: { result: SimulationResultView }) {
  const tests = result.tests.length > 0 ? result.tests : testsFromOutput(result.stdout ?? "");
  const outputs: { id: string; label: string; text: string; tone?: "error" }[] = [
    { id: "execution", label: "Execution", text: joinOutput(result.stdout, result.error && !result.success ? result.error : "") },
  ];
  if (result.stderr?.trim()) outputs.push({ id: "stderr", label: "Errors", text: result.stderr, tone: "error" });
  if (result.prereqs && !result.prereqs.skipped) outputs.push({ id: "prereqs", label: "Prerequisites", text: phaseText(result.prereqs) });
  if (result.cleanup && !result.cleanup.skipped) outputs.push({ id: "cleanup", label: "Cleanup", text: phaseText(result.cleanup) });
  const [tab, setTab] = useState(outputs[0].id);
  const current = outputs.find((output) => output.id === tab) ?? outputs[0];
  const verdict = resultOutcome(result);
  const issues = result.issues ?? [];

  return (
    <section className="overflow-hidden rounded-lg border border-line bg-card">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <VerdictIcon verdict={verdict} />
          <div className="min-w-0">
            <p className="font-mono text-sm font-medium text-ink">
              <a
                href={`https://attack.mitre.org/techniques/${result.technique.replace(".", "/")}/`}
                target="_blank"
                rel="noreferrer"
                className="hover:underline"
              >
                {result.technique}
              </a>
              {tests.length === 1 && tests[0].test_name ? <span className="font-sans text-ink"> · {tests[0].test_name}</span> : null}
            </p>
            {result.guid ? <p className="font-mono text-[11px] text-muted">{result.guid}</p> : null}
            <p className="text-xs text-muted">
              <span className={OUTCOMES[verdict].text}>{OUTCOMES[verdict].description}</span>
              {result.duration ? ` · ${formatDuration(result.duration)}` : ""}
            </p>
          </div>
        </div>
      </header>

      {tests.length > 0 ? (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[36rem] border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-line bg-sidebar text-xs uppercase tracking-wide text-muted">
                <th scope="col" className="w-14 px-4 py-2 font-medium">#</th>
                <th scope="col" className="px-4 py-2 font-medium">Atomic test</th>
                <th scope="col" className="px-4 py-2 font-medium">GUID</th>
                <th scope="col" className="w-24 whitespace-nowrap px-4 py-2 font-medium">Exit code</th>
                <th scope="col" className="w-36 px-4 py-2 font-medium">Outcome</th>
              </tr>
            </thead>
            <tbody>
              {tests.map((test, index) => (
                <TestRow key={`${test.guid ?? test.test_name}-${index}`} test={test} />
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {issues.length > 0 ? <IssueList issues={issues} /> : null}

      <div className="border-t border-line">
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 pt-3">
          <div className="flex flex-wrap gap-1" role="tablist" aria-label="Output">
            {outputs.map((output) => (
              <button
                key={output.id}
                type="button"
                role="tab"
                aria-selected={output.id === current.id}
                onClick={() => setTab(output.id)}
                className={cn(
                  "rounded-md px-2.5 py-1 text-xs",
                  output.id === current.id ? "bg-white/10 text-ink" : "text-muted hover:bg-white/5 hover:text-ink",
                  output.tone === "error" && "text-rose-200",
                )}
              >
                {output.label}
              </button>
            ))}
          </div>
          {current.text ? <CopyButton value={current.text} label={`${current.label} output`} /> : null}
        </div>
        <div className="p-4 pt-2">
          <Terminal text={current.text} empty="No output." />
        </div>
      </div>
    </section>
  );
}

function TestRow({ test }: { test: SimulationTestView }) {
  const code = test.exit_code;
  const ok = code === "0";
  return (
    <tr className="border-t border-line first:border-t-0">
      <td className="px-4 py-2 font-mono text-xs text-muted">{test.test_number ?? "—"}</td>
      <td className="px-4 py-2 text-ink">{test.test_name ?? "—"}</td>
      <td className="px-4 py-2">{test.guid ? <CopyText value={test.guid} label="GUID" /> : <span className="text-muted">—</span>}</td>
      <td className="px-4 py-2">
        {code === null ? (
          <span className="text-muted">—</span>
        ) : (
          <span
            className={cn(
              "rounded px-1.5 py-0.5 font-mono text-xs",
              ok ? "bg-emerald-400/10 text-emerald-200" : "bg-rose-400/10 text-rose-200",
            )}
          >
            {code}
          </span>
        )}
      </td>
      <td className="px-4 py-2">{test.outcome ? <OutcomeBadge outcome={test.outcome} /> : <span className="text-muted">—</span>}</td>
    </tr>
  );
}

/** The errors found in the output. Cleanup errors are listed but do not change the outcome. */
function IssueList({ issues }: { issues: SimulationIssueView[] }) {
  const counted = issues.filter((issue) => issue.source !== "cleanup").length;
  return (
    <div className="border-t border-line px-4 py-3">
      <p className="mb-2 flex items-center gap-1.5 text-xs font-medium text-ink">
        <AlertTriangle className="h-3.5 w-3.5 text-amber-300" aria-hidden="true" />
        {issues.length} {issues.length === 1 ? "error" : "errors"} found in the output
        {counted < issues.length ? <span className="font-normal text-muted">· cleanup errors do not change the outcome</span> : null}
      </p>
      <ul className="flex flex-col gap-1.5">
        {issues.map((issue, index) => (
          <li
            key={index}
            className={cn(
              "rounded-md border px-3 py-2 text-xs",
              issue.source === "cleanup" ? "border-line bg-white/[0.02] text-muted" : "border-amber-400/20 bg-amber-400/[0.05] text-ink",
            )}
          >
            <p className="break-words font-mono leading-5">{issue.message}</p>
            <p className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
              <span className="rounded bg-white/5 px-1.5 py-0.5">{ISSUE_SOURCES[issue.source]}</span>
              {issue.test ? <span className="rounded bg-white/5 px-1.5 py-0.5 font-mono">{issue.test}</span> : null}
              {issue.error_id ? <span className="rounded bg-white/5 px-1.5 py-0.5 font-mono">{issue.error_id}</span> : null}
              {issue.count > 1 ? <span>printed {issue.count} times</span> : null}
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}

const ISSUE_SOURCES: Record<SimulationIssueView["source"], string> = {
  execution: "Execution",
  prerequisites: "Prerequisites",
  cleanup: "Cleanup",
};

const OUTCOMES: Record<SimulationOutcome, { label: string; description: string; text: string; badge: string }> = {
  succeeded: {
    label: "Succeeded",
    description: "Succeeded: exit code 0 and no errors in the output",
    text: "text-emerald-300",
    badge: "bg-emerald-400/10 text-emerald-200",
  },
  errors: {
    label: "Errors in output",
    description: "Exit code 0, but the output has errors",
    text: "text-amber-300",
    badge: "bg-amber-400/10 text-amber-200",
  },
  failed: { label: "Failed", description: "Failed with a non-zero exit code", text: "text-rose-300", badge: "bg-rose-400/10 text-rose-200" },
  timed_out: { label: "Timed out", description: "Timed out", text: "text-amber-300", badge: "bg-amber-400/10 text-amber-200" },
  not_run: {
    label: "Not run",
    description: "No atomic test ran: check that a test fits the server's platform",
    text: "text-muted",
    badge: "bg-white/5 text-muted",
  },
};

function OutcomeBadge({ outcome }: { outcome: SimulationOutcome }) {
  return <span className={cn("whitespace-nowrap rounded px-1.5 py-0.5 text-xs", OUTCOMES[outcome].badge)}>{OUTCOMES[outcome].label}</span>;
}

/** Results recorded before outcomes were judged from the output carry only success. */
function resultOutcome(result: SimulationResultView): SimulationOutcome {
  if (result.outcome) return result.outcome;
  return result.timed_out ? "timed_out" : result.success ? "succeeded" : "failed";
}

/** The run failed only because tests that exited 0 printed errors. */
function onlyOutputErrors(simulation: SimulationView): boolean {
  const summary = simulation.summary;
  if (simulation.status !== "failed" || !summary) return false;
  return summary.errors > 0 && summary.failed === 0 && summary.timed_out === 0 && summary.not_run === 0;
}

/** Command output with the lines Invoke-AtomicTest prints for each test picked out. */
function Terminal({ text, empty, follow = false }: { text: string; empty: string; follow?: boolean }) {
  const ref = useRef<HTMLPreElement>(null);
  useEffect(() => {
    if (follow && ref.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [text, follow]);
  if (!text.trim()) return <p className="text-xs text-muted">{empty}</p>;
  return (
    <pre
      ref={ref}
      className="max-h-[28rem] overflow-auto rounded-md border border-line bg-canvas p-3 font-mono text-xs leading-5 text-ink"
    >
      {text.split("\n").map((line, index) => (
        <span key={index} className={cn("block whitespace-pre-wrap break-words", lineTone(line))}>
          {line || " "}
        </span>
      ))}
    </pre>
  );
}

/** Follows the simulation's log while it runs. */
function LiveLog({ rangeId, logId }: { rangeId: string; logId: string }) {
  const [text, setText] = useState("");
  const offset = useRef(0);

  useEffect(() => {
    let cancelled = false;
    offset.current = 0;
    setText("");
    async function poll() {
      try {
        const chunk = await readRangeLog(rangeId, logId, offset.current);
        if (cancelled) return;
        offset.current = chunk.offset;
        if (chunk.text) setText((current) => (current + stripStamps(chunk.text)).slice(-MAX_LOG_CHARS));
      } catch {
        // The log may not exist for a moment after the run starts.
      }
    }
    void poll();
    const timer = window.setInterval(() => void poll(), LOG_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [rangeId, logId]);

  return (
    <Card title="Live output" bodyClassName="p-3">
      <Terminal text={text} empty="Waiting for output…" follow />
    </Card>
  );
}

/** Outcomes per atomic test when Invoke-AtomicTest logged them, otherwise per run. */
function SummaryTiles({ simulation }: { simulation: SimulationView }) {
  const summary = simulation.summary;
  if (!summary) return null;
  const errors = summary.errors ?? 0;
  const notRun = summary.not_run ?? 0;
  const total = summary.succeeded + errors + summary.failed + summary.timed_out + notRun;
  return (
    <dl className={cn("mt-4 grid grid-cols-2 gap-2", notRun > 0 ? "sm:grid-cols-6" : "sm:grid-cols-5")}>
      <SummaryTile label={summary.tests > 0 ? "Atomic tests run" : "Runs"} value={total} />
      <SummaryTile label="Succeeded" value={summary.succeeded} tone={summary.succeeded > 0 ? "ok" : undefined} />
      <Tooltip content="Exit code 0, but the test or its prerequisites printed errors">
        <div>
          <SummaryTile label="Errors in output" value={errors} tone={errors > 0 ? "warning" : undefined} />
        </div>
      </Tooltip>
      <SummaryTile label="Failed" value={summary.failed} tone={summary.failed > 0 ? "error" : undefined} />
      <SummaryTile label="Timed out" value={summary.timed_out} tone={summary.timed_out > 0 ? "warning" : undefined} />
      {notRun > 0 ? <SummaryTile label="Not run" value={notRun} /> : null}
    </dl>
  );
}

function SummaryTile({ label, value, tone }: { label: string; value: number; tone?: "ok" | "error" | "warning" }) {
  return (
    <div className="rounded-md border border-line bg-canvas px-3 py-2">
      <dt className="text-xs text-muted">{label}</dt>
      <dd
        className={cn(
          "mt-0.5 text-lg font-semibold tabular-nums text-ink",
          tone === "ok" && "text-emerald-300",
          tone === "error" && "text-rose-300",
          tone === "warning" && "text-amber-300",
        )}
      >
        {value}
      </dd>
    </div>
  );
}

function Meta({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      {icon}
      {children}
    </span>
  );
}

function StatusIcon({ status, onlyErrors = false }: { status: SimulationView["status"]; onlyErrors?: boolean }) {
  if (onlyErrors) return <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" aria-label="Errors in output" />;
  if (status === "running") return <Loader2 className="mt-0.5 h-4 w-4 shrink-0 animate-spin text-blue-300" aria-label="Running" />;
  if (status === "succeeded") return <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-300" aria-label="Succeeded" />;
  if (status === "interrupted") return <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" aria-label="Interrupted" />;
  return <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-300" aria-label="Failed" />;
}

function VerdictIcon({ verdict }: { verdict: SimulationOutcome }) {
  if (verdict === "succeeded") return <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-300" aria-hidden="true" />;
  if (verdict === "timed_out") return <Timer className="h-5 w-5 shrink-0 text-amber-300" aria-hidden="true" />;
  if (verdict === "errors") return <AlertTriangle className="h-5 w-5 shrink-0 text-amber-300" aria-hidden="true" />;
  if (verdict === "not_run") return <Ban className="h-5 w-5 shrink-0 text-muted" aria-hidden="true" />;
  return <XCircle className="h-5 w-5 shrink-0 text-rose-300" aria-hidden="true" />;
}

function simulationLabel(simulation: Pick<SimulationView, "technique" | "guids">): string {
  const count = simulation.guids?.length ?? 0;
  if (count === 0) return simulation.technique;
  return `${simulation.technique} · ${count} ${count === 1 ? "test" : "tests"}`;
}

function repositoryProblem(value: string): string | undefined {
  if (!value) return undefined;
  const url = /^(?:https?:\/\/)?(?:www\.)?github\.com\/([^/\s]+)\/([^/\s]+?)(?:\.git)?\/?$/i.exec(value);
  const name = url ? url[2] : value.includes("/") ? value.split("/")[1] : "atomic-red-team";
  if (!url && value.split("/").length > 2) return "Use https://github.com/<owner>/atomic-red-team.";
  if (name.toLowerCase() !== "atomic-red-team") return "The repository must be named atomic-red-team.";
  return undefined;
}

function duplicateName(rows: ArgRow[]): string | undefined {
  const seen = new Set<string>();
  for (const row of rows) {
    const name = row.name.trim();
    if (!name) continue;
    if (seen.has(name)) return name;
    seen.add(name);
  }
  return undefined;
}

/** Invoke-AtomicTest prints "Executing test: T1059.003-1 Name" for each test it runs. */
function testsFromOutput(stdout: string): SimulationTestView[] {
  const tests: SimulationTestView[] = [];
  for (const match of stdout.matchAll(/^Executing test: (T\d{4}(?:\.\d{3})?)-(\d+) (.+)$/gm)) {
    tests.push({ technique: match[1], test_number: match[2], test_name: match[3].trim(), guid: null, exit_code: null, executed_at: null });
  }
  return tests;
}

function lineTone(line: string): string | undefined {
  if (/^(PathToAtomicsFolder|Executing test:|GetPrereq's for:|Executing cleanup for test:)/.test(line)) return "text-sky-300";
  if (/^(Done executing test:|Done executing cleanup for test:|Prerequisites met:)/.test(line)) return "text-emerald-300";
  if (/^Exit code: (?!0\b)/.test(line)) return "text-rose-300";
  if (/^\s*\+ (CategoryInfo|FullyQualifiedErrorId) /.test(line) || /^At (line:\d+|.+:\d+) char:\d+/.test(line)) return "text-rose-300/70";
  if (/(Prerequisites not met|Failed to meet prereq|timed out|^fatal:|FAILED!|Exception|\berror\b|is not recognized as|command not found|No such file or directory|Access is denied)/i.test(line))
    return "text-rose-300";
  if (/^(TASK|PLAY) \[/.test(line)) return "text-muted";
  return undefined;
}

function joinOutput(...parts: (string | undefined)[]): string {
  return parts.filter((part) => part && part.trim()).join("\n\n");
}

function phaseText(phase: SimulationPhaseView): string {
  return joinOutput(phase.stdout, phase.stderr);
}

function stripStamps(text: string): string {
  return text.replace(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z /gm, "");
}

/** Ansible reports durations as H:MM:SS.ffffff. */
function formatDuration(delta: string): string {
  const match = /^(\d+):(\d{2}):(\d{2})(?:\.(\d+))?$/.exec(delta);
  if (!match) return delta;
  const seconds = Number(match[1]) * 3600 + Number(match[2]) * 60 + Number(match[3]) + Number(`0.${match[4] ?? "0"}`);
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const minutes = Math.floor(seconds / 60);
  return `${minutes} min ${Math.round(seconds % 60)} s`;
}

function elapsed(start: string, end: string): string {
  const seconds = Math.max(0, Math.round((Date.parse(end) - Date.parse(start)) / 1000));
  if (Number.isNaN(seconds)) return "";
  if (seconds < 60) return `${seconds} s`;
  return `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
}
