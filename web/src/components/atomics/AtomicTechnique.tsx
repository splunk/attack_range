import { ChevronDown, ExternalLink } from "lucide-react";
import { useEffect, useState } from "react";

import { ApiError, getAtomicTechnique } from "@/api/client";
import type { AtomicTechniqueView, AtomicTestView } from "@/api/types";
import { Button } from "@/components/ui/Button";
import { CopyText } from "@/components/ui/CopyButton";
import { cn } from "@/lib/cn";

/** Shared by the simulation form and the atomics explorer. */

export type Platform = "windows" | "linux" | "macos";

const CATALOG_DELAY_MS = 400;

/** Loads the technique's atomic tests a moment after the id, repository, or branch stops changing. */
export function useAtomicTechnique(technique: string, repository: string, branch: string) {
  const [state, setState] = useState<{
    technique: AtomicTechniqueView | null;
    loading: boolean;
    error: string | null;
    notFound: boolean;
  }>({ technique: null, loading: false, error: null, notFound: false });

  useEffect(() => {
    if (!technique) {
      setState({ technique: null, loading: false, error: null, notFound: false });
      return;
    }
    let cancelled = false;
    setState((current) => ({ ...current, loading: true, error: null, notFound: false }));
    const timer = window.setTimeout(async () => {
      try {
        const loaded = await getAtomicTechnique(technique, repository || undefined, branch || undefined);
        if (!cancelled) setState({ technique: loaded, loading: false, error: null, notFound: false });
      } catch (err) {
        if (cancelled) return;
        setState({
          technique: null,
          loading: false,
          error: err instanceof Error ? err.message : "Could not read the atomic tests.",
          notFound: err instanceof ApiError && err.status === 404,
        });
      }
    }, CATALOG_DELAY_MS);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [technique, repository, branch]);

  return state;
}


/** The technique's name and its description from MITRE ATT&CK. */
export function TechniqueSummary({ technique }: { technique: AtomicTechniqueView }) {
  const [expanded, setExpanded] = useState(false);
  const paragraphs = (technique.description ?? "").split("\n\n").filter(Boolean);
  const shown = expanded ? paragraphs : paragraphs.slice(0, 1);
  return (
    <section className="rounded-md border border-line bg-canvas p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-mono text-xs text-primary">{technique.technique}</p>
          <h3 className="mt-0.5 text-sm font-semibold text-ink">{technique.display_name}</h3>
        </div>
        <div className="flex shrink-0 items-center gap-3 text-xs">
          <a href={technique.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-muted hover:text-ink">
            MITRE ATT&CK <ExternalLink className="h-3 w-3" />
          </a>
          <a href={technique.source} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-muted hover:text-ink">
            Atomics <ExternalLink className="h-3 w-3" />
          </a>
        </div>
      </div>
      {shown.length > 0 ? (
        <div className="mt-2 flex flex-col gap-2 text-sm leading-6 text-muted">
          {shown.map((paragraph, index) => (
            <p key={index}>{paragraph}</p>
          ))}
          {paragraphs.length > 1 ? (
            <button type="button" className="self-start text-xs text-ink hover:underline" onClick={() => setExpanded((current) => !current)}>
              {expanded ? "Show less" : `Show more (${paragraphs.length - 1} more ${paragraphs.length === 2 ? "paragraph" : "paragraphs"})`}
            </button>
          ) : null}
        </div>
      ) : (
        <p className="mt-2 text-sm text-muted">No ATT&CK description is published with these atomics.</p>
      )}
    </section>
  );
}


/** The atomic tests of the technique, each with a checkbox. */
export function AtomicTestPicker({
  tests,
  platform,
  selected,
  onChange,
}: {
  tests: AtomicTestView[];
  platform: Platform | undefined;
  /** Without `selected` and `onChange` the list only shows the tests. */
  selected?: Set<string>;
  onChange?: (next: Set<string>) => void;
}) {
  const picking = selected !== undefined && onChange !== undefined;
  const [open, setOpen] = useState<Set<string>>(new Set());
  const compatible = tests.filter((test) => runsOn(test, platform));
  const others = tests.length - compatible.length;
  const allSelected = picking && tests.length > 0 && tests.every((test) => selected.has(test.guid));

  function toggle(guid: string) {
    if (!picking) return;
    const next = new Set(selected);
    if (next.has(guid)) next.delete(guid);
    else next.add(guid);
    onChange(next);
  }

  function toggleOpen(guid: string) {
    setOpen((current) => {
      const next = new Set(current);
      if (next.has(guid)) next.delete(guid);
      else next.add(guid);
      return next;
    });
  }

  if (tests.length === 0) {
    return <p className="text-sm text-muted">This technique has no atomic tests in the chosen repository.</p>;
  }

  return (
    <section className="overflow-hidden rounded-md border border-line">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-sidebar px-3 py-2">
        <p className="text-xs text-muted">
          {picking ? (
            <>
              <span className="font-medium text-ink">{selected.size}</span> of {tests.length} atomic tests selected
            </>
          ) : (
            <>
              <span className="font-medium text-ink">{tests.length}</span> atomic {tests.length === 1 ? "test" : "tests"}
            </>
          )}
          {platform && others > 0
            ? ` · ${others} ${others === 1 ? "is" : "are"} not for ${platformLabel(platform)}${picking ? ` and Invoke-AtomicTest skips ${others === 1 ? "it" : "them"}` : ""}`
            : ""}
        </p>
        <div className={cn("flex items-center gap-1", !picking && "hidden")}>
          {platform && others > 0 ? (
            <Button size="sm" variant="ghost" onClick={() => onChange?.(new Set(compatible.map((test) => test.guid)))}>
              {platformLabel(platform)} tests
            </Button>
          ) : null}
          <Button size="sm" variant="ghost" onClick={() => onChange?.(allSelected ? new Set() : new Set(tests.map((test) => test.guid)))}>
            {allSelected ? "Select none" : "Select all"}
          </Button>
        </div>
      </div>
      <ul className="max-h-[28rem] overflow-y-auto">
        {tests.map((test) => {
          const fits = runsOn(test, platform);
          const expanded = open.has(test.guid);
          return (
            <li key={test.guid || test.number} className={cn("border-t border-line first:border-t-0", !fits && "opacity-60")}>
              <div className="flex items-start gap-3 px-3 py-2.5">
                {picking ? (
                  <input
                    type="checkbox"
                    className="mt-1"
                    aria-label={`Run ${test.name}`}
                    checked={selected.has(test.guid)}
                    disabled={!test.guid}
                    onChange={() => toggle(test.guid)}
                  />
                ) : null}
                <div className="min-w-0 flex-1">
                  <button type="button" className="flex w-full items-start justify-between gap-3 text-left" onClick={() => toggleOpen(test.guid)}>
                    <span className="min-w-0">
                      <span className="text-sm text-ink">
                        <span className="mr-1.5 font-mono text-xs text-muted">{test.number}.</span>
                        {test.name}
                      </span>
                      <span className="mt-1 flex flex-wrap items-center gap-1.5">
                        {test.platforms.map((name) => (
                          <span
                            key={name}
                            className={cn(
                              "rounded px-1.5 text-[11px] leading-5",
                              platform && name === platform ? "bg-emerald-400/10 text-emerald-200" : "bg-white/5 text-muted",
                            )}
                          >
                            {name}
                          </span>
                        ))}
                        {test.executor ? <span className="rounded bg-white/5 px-1.5 font-mono text-[11px] leading-5 text-muted">{test.executor}</span> : null}
                        {test.elevation_required ? (
                          <span className="rounded bg-amber-400/10 px-1.5 text-[11px] leading-5 text-amber-200">admin</span>
                        ) : null}
                      </span>
                    </span>
                    <ChevronDown className={cn("mt-0.5 h-4 w-4 shrink-0 text-muted transition-transform", expanded && "rotate-180")} />
                  </button>
                  {expanded ? (
                    <div className="mt-2 flex flex-col gap-2">
                      {test.description ? <p className="whitespace-pre-line text-xs leading-5 text-muted">{test.description}</p> : null}
                      <p className="text-xs text-muted">
                        GUID <CopyText value={test.guid} label="GUID" />
                      </p>
                      {test.input_arguments.length > 0 ? (
                        <table className="w-full text-left text-xs">
                          <thead>
                            <tr className="text-muted">
                              <th className="py-1 pr-3 font-medium">Input argument</th>
                              <th className="py-1 pr-3 font-medium">Default</th>
                              <th className="py-1 font-medium">Description</th>
                            </tr>
                          </thead>
                          <tbody>
                            {test.input_arguments.map((argument) => (
                              <tr key={argument.name} className="border-t border-line align-top">
                                <td className="py-1 pr-3 font-mono text-ink">{argument.name}</td>
                                <td className="max-w-[16rem] break-all py-1 pr-3 font-mono text-muted">{argument.default || "—"}</td>
                                <td className="py-1 text-muted">{argument.description}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}


/** Whether Invoke-AtomicTest runs the test on a server of this platform. Unknown platforms allow every test. */
export function runsOn(test: { platforms: string[] }, platform: Platform | undefined): boolean {
  return !platform || test.platforms.length === 0 || test.platforms.includes(platform);
}

export function platformLabel(platform: Platform): string {
  return platform === "windows" ? "Windows" : platform === "macos" ? "macOS" : "Linux";
}
