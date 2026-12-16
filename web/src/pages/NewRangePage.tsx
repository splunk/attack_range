import {
  ChevronDown,
  FolderOpen,
  HardDrive,
  LayoutTemplate,
  Loader2,
  Network,
  Rocket,
  Server,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { buildRange, getTemplate, listTemplates } from "@/api/client";
import type { ProvisionResult, TemplateSummary } from "@/api/types";
import { PerimeterEditor } from "@/components/perimeter/PerimeterEditor";
import { ProvisionResultView } from "@/components/ranges/ProvisionResultView";
import { ProviderBadge, TemplatePicker, providerLabel, templateTitle } from "@/components/ranges/TemplatePicker";
import { emptySource, nameProblem, sourceProblem, toBuildBody, type SourceValues } from "@/components/ranges/source";
import { Button } from "@/components/ui/Button";
import { Field, SelectInput, TextArea, TextInput } from "@/components/ui/Field";
import { Notice } from "@/components/ui/Notice";
import { Page } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/StateMessage";
import { useToast } from "@/components/ui/Toaster";
import { useAsync } from "@/hooks/useAsync";
import { cn } from "@/lib/cn";
import { ANYWHERE } from "@/lib/perimeter";
import { stateLabel } from "@/lib/states";
import { machineFor, readTemplate, type TemplateModel } from "@/lib/templateModel";

export function NewRangePage() {
  const navigate = useNavigate();
  const toast = useToast();
  const templates = useAsync(() => listTemplates(), []);
  const [params] = useSearchParams();
  const [values, setValues] = useState<SourceValues>(() => ({
    ...emptySource(),
    template: params.get("template") ?? "",
  }));
  const [localState, setLocalState] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<ProvisionResult | null>(null);
  const [model, setModel] = useState<TemplateModel | null>(null);
  const [modelLoading, setModelLoading] = useState(false);
  const [advanced, setAdvanced] = useState(false);

  function patch(partial: Partial<SourceValues>) {
    setValues((current) => ({ ...current, ...partial }));
  }

  // Read the chosen template: its perimeter seeds the editor, the rest feeds the summary.
  const template = values.mode === "template" ? values.template : "";
  useEffect(() => {
    setModel(null);
    if (!template) {
      setValues((current) => ({ ...current, perimeter: null, templatePerimeter: null }));
      return;
    }
    let cancelled = false;
    setModelLoading(true);
    getTemplate(template)
      .then((detail) => {
        if (cancelled) return;
        const read = readTemplate(detail);
        const sources = read.networks[0]?.perimeter ?? [];
        const known = sources.length > 0 ? sources : null;
        setModel(read);
        setValues((current) => ({ ...current, perimeter: known, templatePerimeter: known }));
      })
      .catch(() => {
        if (!cancelled) setValues((current) => ({ ...current, perimeter: null, templatePerimeter: null }));
      })
      .finally(() => {
        if (!cancelled) setModelLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [template]);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const issue = sourceProblem(values);
    setProblem(issue);
    if (issue) return;
    setPending(true);
    setResult(null);
    try {
      const outcome = await buildRange(toBuildBody(values, localState));
      if ("success" in outcome) {
        setResult(outcome);
        return;
      }
      toast({ title: "Build started", description: `${outcome.name} is ${stateLabel(outcome.state)}.` });
      navigate(`/ranges/${outcome.range_id}`);
    } catch (err) {
      setProblem(err instanceof Error ? err.message : "Build failed.");
    } finally {
      setPending(false);
    }
  }

  const list = templates.data?.templates ?? [];
  const selected = list.find((item) => item.name === values.template) ?? null;
  const templateKnown = values.mode === "template" && values.templatePerimeter !== null;
  const nameIssue = nameProblem(values.name);
  const ready = values.mode === "template" ? Boolean(values.template) : Boolean(values.location.trim());

  return (
    <Page
      title="Build a range"
      back={{ to: "/ranges", label: "Ranges" }}
      description="Pick a template, adjust who can reach it, and start the build. You can follow it on the range page."
    >
      <form onSubmit={onSubmit} className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="flex min-w-0 flex-col gap-4">
          {problem ? (
            <Notice title="Cannot build yet" tone="error">
              {problem}
            </Notice>
          ) : null}

          <Step
            number={1}
            title="Choose a source"
            description="A stored template, or template files on the machine running the API."
            done={ready}
            aside={
              <Segmented
                value={values.mode}
                onChange={(mode) => patch({ mode })}
                options={[
                  { value: "template", label: "Template", icon: <LayoutTemplate className="h-3.5 w-3.5" /> },
                  { value: "location", label: "Path", icon: <FolderOpen className="h-3.5 w-3.5" /> },
                ]}
              />
            }
          >
            {values.mode === "template" ? (
              templates.error ? (
                <Notice title="Templates are unavailable" tone="error">
                  <p>{templates.error}</p>
                  <Button className="mt-3" variant="secondary" onClick={templates.reload}>
                    Retry
                  </Button>
                </Notice>
              ) : templates.loading && !templates.data ? (
                <TemplateSkeleton />
              ) : list.length === 0 ? (
                <EmptyState
                  title="No templates yet"
                  action={
                    <Link to="/templates/new">
                      <Button variant="secondary">Save a template</Button>
                    </Link>
                  }
                >
                  Save one, or build from a path instead.
                </EmptyState>
              ) : (
                <TemplatePicker templates={list} value={values.template} onChange={(name) => patch({ template: name })} />
              )
            ) : (
              <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_12rem]">
                <Field label="Path" hint="A template .yaml file, or a directory of them.">
                  <TextInput
                    value={values.location}
                    onChange={(event) => patch({ location: event.target.value })}
                    placeholder="/path/to/template"
                    spellCheck={false}
                    className="font-mono"
                  />
                </Field>
                <Field label="Provider" hint="Needed when the files bind several.">
                  <SelectInput
                    value={values.provider}
                    onChange={(event) => patch({ provider: event.target.value as SourceValues["provider"] })}
                  >
                    <option value="">Only one in files</option>
                    <option value="aws">AWS</option>
                    <option value="azure">Azure</option>
                    <option value="gcp">GCP</option>
                    <option value="vmware">VMware</option>
                  </SelectInput>
                </Field>
              </div>
            )}
          </Step>

          <Step
            number={2}
            title="Name the range"
            description="Optional. Without a name the template network name is used."
            done={Boolean(values.name.trim()) && !nameIssue}
          >
            <Field
              label="Range name"
              error={nameIssue ?? undefined}
              hint="Lowercase letters, digits, and hyphens. Cloud resources keep the network name."
            >
              <TextInput
                value={values.name}
                onChange={(event) => patch({ name: event.target.value })}
                placeholder={selected?.network ?? model?.networks[0]?.name ?? "windows-lab"}
                spellCheck={false}
                aria-invalid={Boolean(nameIssue) || undefined}
                className={cn("max-w-md", nameIssue && "border-rose-400/60")}
              />
            </Field>
          </Step>

          <Step
            number={3}
            title="Who can reach the lab"
            description={
              templateKnown
                ? "Perimeter from the template: outside addresses allowed into the internet-exposed segments and the WireGuard gateway."
                : values.mode === "template" && values.template
                  ? "This template sets no perimeter. Add addresses to restrict access, or leave it empty to keep the template as it is."
                  : "Outside addresses allowed into the internet-exposed segments and the WireGuard gateway. Leave empty to keep the template perimeter."
            }
            done={(values.perimeter?.length ?? 0) > 0}
          >
            <PerimeterEditor
              value={values.perimeter ?? []}
              onChange={(next) => patch({ perimeter: next.length > 0 || templateKnown ? next : null })}
            />
          </Step>

          <section className="rounded-lg border border-line bg-card">
            <button
              type="button"
              aria-expanded={advanced}
              onClick={() => setAdvanced((current) => !current)}
              className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left"
            >
              <span>
                <span className="block text-sm font-medium text-ink">Advanced options</span>
                <span className="block text-xs text-muted">Terraform state location and field replacements.</span>
              </span>
              <ChevronDown className={cn("h-4 w-4 shrink-0 text-muted transition-transform", advanced && "rotate-180")} />
            </button>
            {advanced ? (
              <div className="flex flex-col gap-5 border-t border-line p-4">
                <div>
                  <p className="mb-2 text-sm text-ink">Terraform state</p>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <ChoiceCard
                      active={!localState}
                      onSelect={() => setLocalState(false)}
                      title="Remote"
                      description="S3, Azure Blob Storage, or Cloud Storage. Recommended."
                    />
                    <ChoiceCard
                      active={localState}
                      onSelect={() => setLocalState(true)}
                      title="Local"
                      description="Kept in the range folder on this machine."
                    />
                  </div>
                </div>
                <Field
                  label="Field replacements"
                  hint="One per line: NAME.PATH=VALUE. VALUE is YAML. Leave empty to keep the template as it is."
                >
                  <TextArea
                    value={values.sets}
                    onChange={(event) => patch({ sets: event.target.value })}
                    placeholder="splunk-aws.spec.aws.instanceType=t3.large"
                    spellCheck={false}
                  />
                </Field>
              </div>
            ) : null}
          </section>

          {result ? <ProvisionResultView result={result} /> : null}
        </div>

        <Summary
          values={values}
          selected={selected}
          model={model}
          modelLoading={modelLoading}
          localState={localState}
          pending={pending}
          ready={ready && !nameIssue}
        />
      </form>
    </Page>
  );
}

function Summary({
  values,
  selected,
  model,
  modelLoading,
  localState,
  pending,
  ready,
}: {
  values: SourceValues;
  selected: TemplateSummary | null;
  model: TemplateModel | null;
  modelLoading: boolean;
  localState: boolean;
  pending: boolean;
  ready: boolean;
}) {
  const network = model?.networks[0];
  const perimeter = values.perimeter;
  const open = perimeter !== null && perimeter.includes(ANYWHERE);
  const name = values.name.trim().toLowerCase() || selected?.network || network?.name || "—";
  const sets = values.sets.split("\n").filter((line) => line.trim()).length;

  return (
    <aside className="flex flex-col gap-4 lg:sticky lg:top-6">
      <section className="rounded-lg border border-line bg-card">
        <header className="border-b border-line px-4 py-3">
          <h2 className="text-sm font-medium text-ink">Summary</h2>
        </header>
        <dl className="flex flex-col gap-3 px-4 py-4 text-sm">
          <Row label="Source">
            {values.mode === "template" ? (
              selected ? (
                <span className="flex min-w-0 items-center justify-end gap-1.5">
                  <span className="truncate">{templateTitle(selected)}</span>
                  <ProviderBadge provider={selected.provider} />
                </span>
              ) : (
                <span className="text-muted">No template selected</span>
              )
            ) : values.location.trim() ? (
              <span className="truncate font-mono text-xs" title={values.location}>
                {values.location.trim()}
              </span>
            ) : (
              <span className="text-muted">No path</span>
            )}
          </Row>
          <Row label="Name">
            <span className="truncate font-mono text-xs">{name}</span>
          </Row>
          {values.mode === "location" ? (
            <Row label="Provider">{values.provider ? providerLabel(values.provider) : "From files"}</Row>
          ) : null}
          {model?.locations.length ? <Row label="Region">{model.locations.join(", ")}</Row> : null}
          <Row label="Perimeter">
            {perimeter === null ? (
              <span className="text-muted">From template</span>
            ) : (
              <span className={cn("inline-flex items-center gap-1", open ? "text-amber-300" : "text-ink")}>
                {open ? <ShieldAlert className="h-3.5 w-3.5" /> : <ShieldCheck className="h-3.5 w-3.5 text-primary" />}
                {open ? "Anywhere" : `${perimeter.length} ${perimeter.length === 1 ? "source" : "sources"}`}
              </span>
            )}
          </Row>
          <Row label="State">
            <span className="inline-flex items-center gap-1">
              <HardDrive className="h-3.5 w-3.5 text-muted" />
              {localState ? "Local" : "Remote"}
            </span>
          </Row>
          {sets > 0 ? <Row label="Replacements">{sets}</Row> : null}
        </dl>

        {values.mode === "template" && (modelLoading || model) ? (
          <div className="border-t border-line px-4 py-4">
            {modelLoading && !model ? (
              <p className="flex items-center gap-2 text-xs text-muted">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Reading template
              </p>
            ) : model ? (
              <div className="flex flex-col gap-3">
                {network ? (
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="inline-flex items-center gap-1.5 text-muted">
                      <Network className="h-3.5 w-3.5" />
                      {network.name}
                    </span>
                    <span className="font-mono text-muted">
                      {network.cidr} · {network.segments.length} seg
                    </span>
                  </div>
                ) : null}
                <div>
                  <p className="mb-1.5 text-xs text-muted">
                    {model.servers.length} {model.servers.length === 1 ? "server" : "servers"}
                  </p>
                  <ul className="flex flex-col gap-1">
                    {model.servers.map((server) => {
                      const machine = machineFor(server, model.machines);
                      return (
                        <li
                          key={server.name}
                          className="flex items-center gap-2 rounded-md border border-line bg-canvas px-2 py-1.5"
                        >
                          <Server className="h-3.5 w-3.5 shrink-0 text-muted" />
                          <span className="min-w-0 flex-1 truncate text-xs text-ink">{server.name}</span>
                          {machine?.kind ? (
                            <span className="shrink-0 font-mono text-[10px] text-muted">{machine.kind}</span>
                          ) : null}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              </div>
            ) : null}
          </div>
        ) : null}

        <div className="border-t border-line p-4">
          <Button type="submit" disabled={pending || !ready} className="w-full">
            {pending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Rocket className="h-4 w-4" />}
            {pending ? "Starting…" : "Build range"}
          </Button>
          <p className="mt-2 text-center text-xs leading-5 text-muted">
            Creates infrastructure on the provider. You can destroy it from the range page.
          </p>
        </div>
      </section>
    </aside>
  );
}

function Step({
  number,
  title,
  description,
  done,
  aside,
  children,
}: {
  number: number;
  title: string;
  description: string;
  done: boolean;
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="rounded-lg border border-line bg-card">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div className="flex min-w-0 items-start gap-3">
          <span
            className={cn(
              "mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-xs font-semibold",
              done ? "border-primary bg-primary text-[#04140C]" : "border-line text-muted",
            )}
          >
            {number}
          </span>
          <div className="min-w-0">
            <h2 className="text-sm font-medium text-ink">{title}</h2>
            <p className="mt-0.5 text-xs leading-5 text-muted">{description}</p>
          </div>
        </div>
        {aside}
      </header>
      <div className="p-4">{children}</div>
    </section>
  );
}

function Segmented<T extends string>({
  value,
  onChange,
  options,
}: {
  value: T;
  onChange: (value: T) => void;
  options: { value: T; label: string; icon?: ReactNode }[];
}) {
  return (
    <div role="radiogroup" className="flex gap-1 rounded-md border border-line bg-canvas p-0.5">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          role="radio"
          aria-checked={value === option.value}
          onClick={() => onChange(option.value)}
          className={cn(
            "inline-flex h-7 items-center gap-1.5 rounded px-2.5 text-xs font-medium",
            value === option.value ? "bg-white/10 text-ink" : "text-muted hover:text-ink",
          )}
        >
          {option.icon}
          {option.label}
        </button>
      ))}
    </div>
  );
}

function ChoiceCard({
  active,
  onSelect,
  title,
  description,
}: {
  active: boolean;
  onSelect: () => void;
  title: string;
  description: string;
}) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={active}
      onClick={onSelect}
      className={cn(
        "flex items-start gap-2.5 rounded-lg border p-3 text-left",
        active ? "border-primary bg-primary/[0.07]" : "border-line bg-canvas hover:border-white/20",
      )}
    >
      <span
        className={cn(
          "mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border",
          active ? "border-primary" : "border-line",
        )}
      >
        {active ? <span className="h-2 w-2 rounded-full bg-primary" /> : null}
      </span>
      <span>
        <span className="block text-sm font-medium text-ink">{title}</span>
        <span className="block text-xs text-muted">{description}</span>
      </span>
    </button>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <dt className="shrink-0 text-xs text-muted">{label}</dt>
      <dd className="min-w-0 text-right text-sm text-ink">{children}</dd>
    </div>
  );
}

function TemplateSkeleton() {
  return (
    <div className="grid gap-2 sm:grid-cols-2" aria-label="Loading templates">
      {Array.from({ length: 4 }, (_, index) => (
        <div key={index} className="h-[4.25rem] animate-pulse rounded-lg border border-line bg-canvas" />
      ))}
    </div>
  );
}
