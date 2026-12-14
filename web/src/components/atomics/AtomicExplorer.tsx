import { ArrowRight, Loader2, Search } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import { listAtomics } from "@/api/client";
import type { AtomicIndexTechniqueView, AtomicIndexView } from "@/api/types";
import {
  AtomicTestPicker,
  TechniqueSummary,
  platformLabel,
  runsOn,
  useAtomicTechnique,
  type Platform,
} from "@/components/atomics/AtomicTechnique";
import { Button } from "@/components/ui/Button";
import { SelectInput, TextInput } from "@/components/ui/Field";
import { Notice } from "@/components/ui/Notice";
import { cn } from "@/lib/cn";

const PLATFORMS: Platform[] = ["windows", "linux", "macos"];

/** Browse every technique that has atomic tests: search, filter by tactic and platform, and read one. */
export function AtomicExplorer({
  repository = "",
  branch = "",
  platform: initialPlatform,
  onUse,
  useLabel = "Use this technique",
  className,
}: {
  repository?: string;
  branch?: string;
  /** The platform filter to start with, for example the target server's. */
  platform?: Platform;
  /** When set, the detail panel offers a button that hands the technique back. */
  onUse?: (technique: string) => void;
  useLabel?: string;
  className?: string;
}) {
  const index = useAtomicIndex(repository, branch);
  const [query, setQuery] = useState("");
  const [tactic, setTactic] = useState("");
  const [platform, setPlatform] = useState<Platform | "">(initialPlatform ?? "");
  const [chosen, setChosen] = useState<string | null>(null);

  useEffect(() => setPlatform(initialPlatform ?? ""), [initialPlatform]);

  const matches = useMemo(() => {
    const techniques = index.data?.techniques ?? [];
    const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return techniques
      .map((technique) => ({
        technique,
        tests: platform ? technique.tests.filter((test) => runsOn(test, platform)) : technique.tests,
      }))
      .filter(({ technique, tests }) => {
        if (tests.length === 0) return false;
        if (tactic && !technique.tactics.includes(tactic)) return false;
        if (words.length === 0) return true;
        const haystack = [technique.technique, technique.name, ...tests.flatMap((test) => [test.name, test.guid])]
          .join(" ")
          .toLowerCase();
        return words.every((word) => haystack.includes(word));
      });
  }, [index.data, query, tactic, platform]);

  const groups = useMemo(() => {
    const tactics = tactic ? [tactic] : index.data?.tactics ?? [];
    return tactics
      .map((name) => ({ name, techniques: matches.filter(({ technique }) => technique.tactics.includes(name)) }))
      .filter((group) => group.techniques.length > 0);
  }, [matches, tactic, index.data]);

  const testCount = matches.reduce((total, match) => total + match.tests.length, 0);
  const shown = chosen ?? groups[0]?.techniques[0]?.technique.technique ?? null;

  return (
    <div className={cn("flex min-h-0 flex-col gap-4", className)}>
      <div className="grid gap-2 md:grid-cols-[minmax(0,1fr)_minmax(0,14rem)_auto]">
        <label className="relative block">
          <span className="sr-only">Search techniques and atomic tests</span>
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-muted" />
          <TextInput
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search by technique id, name, atomic test, or GUID"
            className="pl-9"
            autoComplete="off"
            spellCheck={false}
          />
        </label>
        <SelectInput aria-label="Tactic" value={tactic} onChange={(event) => setTactic(event.target.value)}>
          <option value="">All tactics</option>
          {(index.data?.tactics ?? []).map((name) => (
            <option key={name} value={name}>
              {tacticLabel(name)}
            </option>
          ))}
        </SelectInput>
        <div className="flex rounded-md border border-line p-0.5" role="group" aria-label="Platform">
          {(["", ...PLATFORMS] as const).map((value) => (
            <button
              key={value || "all"}
              type="button"
              aria-pressed={platform === value}
              onClick={() => setPlatform(value)}
              className={cn(
                "rounded px-2.5 py-1 text-xs",
                platform === value ? "bg-white/10 text-ink" : "text-muted hover:text-ink",
              )}
            >
              {value ? platformLabel(value) : "All"}
            </button>
          ))}
        </div>
      </div>

      {index.error ? (
        <Notice title="Could not read the atomics index" tone="error">
          {index.error}
        </Notice>
      ) : null}

      {index.loading && !index.data ? (
        <p className="flex items-center gap-2 text-sm text-muted">
          <Loader2 className="h-4 w-4 animate-spin" />
          Reading the atomics index…
        </p>
      ) : index.data ? (
        <div className="grid min-h-0 gap-4 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
          <section className="flex min-h-0 flex-col overflow-hidden rounded-lg border border-line bg-card">
            <p className="border-b border-line px-3 py-2 text-xs text-muted">
              <span className="font-medium text-ink">{matches.length}</span> techniques ·{" "}
              <span className="font-medium text-ink">{testCount}</span> atomic tests
              {platform ? ` for ${platformLabel(platform)}` : ""}
            </p>
            {groups.length === 0 ? (
              <p className="px-3 py-6 text-center text-sm text-muted">No technique matches.</p>
            ) : (
              <div className="max-h-[36rem] overflow-y-auto">
                {groups.map((group) => (
                  <div key={group.name}>
                    <h3 className="sticky top-0 z-10 border-b border-line bg-sidebar px-3 py-1.5 text-[11px] font-medium uppercase tracking-wide text-muted">
                      {tacticLabel(group.name)} <span className="font-normal">({group.techniques.length})</span>
                    </h3>
                    <ul>
                      {group.techniques.map(({ technique, tests }) => (
                        <li key={`${group.name}-${technique.technique}`}>
                          <TechniqueRow
                            technique={technique}
                            tests={tests.length}
                            selected={technique.technique === shown}
                            onSelect={() => setChosen(technique.technique)}
                          />
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            )}
          </section>
          {shown ? (
            <TechniqueDetail
              key={shown}
              technique={shown}
              repository={repository}
              branch={branch}
              platform={platform || undefined}
              tactics={index.data.techniques.find((entry) => entry.technique === shown)?.tactics ?? []}
              onUse={onUse}
              useLabel={useLabel}
            />
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function TechniqueRow({
  technique,
  tests,
  selected,
  onSelect,
}: {
  technique: AtomicIndexTechniqueView;
  tests: number;
  selected: boolean;
  onSelect: () => void;
}) {
  const platforms = PLATFORMS.filter((platform) => technique.tests.some((test) => test.platforms.includes(platform)));
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-current={selected}
      className={cn(
        "flex w-full items-start gap-3 border-b border-line px-3 py-2 text-left last:border-b-0 hover:bg-white/[0.03]",
        selected && "bg-primary/[0.08]",
      )}
    >
      <span className="w-[4.75rem] shrink-0 font-mono text-xs leading-5 text-primary">{technique.technique}</span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm leading-5 text-ink">{technique.name}</span>
        <span className="mt-0.5 flex flex-wrap items-center gap-1 text-[11px] text-muted">
          {tests} {tests === 1 ? "test" : "tests"}
          {platforms.map((platform) => (
            <span key={platform} className="rounded bg-white/5 px-1">
              {platformLabel(platform)}
            </span>
          ))}
        </span>
      </span>
    </button>
  );
}

function TechniqueDetail({
  technique,
  repository,
  branch,
  platform,
  tactics,
  onUse,
  useLabel,
}: {
  technique: string;
  repository: string;
  branch: string;
  platform: Platform | undefined;
  tactics: string[];
  onUse?: (technique: string) => void;
  useLabel: string;
}) {
  const loaded = useAtomicTechnique(technique, repository, branch);
  return (
    <section className="flex min-w-0 flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          {tactics.map((name) => (
            <span key={name} className="rounded-full border border-line px-2 text-[11px] leading-5 text-muted">
              {tacticLabel(name)}
            </span>
          ))}
        </div>
        {onUse ? (
          <Button size="sm" onClick={() => onUse(technique)}>
            {useLabel}
            <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        ) : null}
      </div>
      {loaded.error ? (
        <Notice title="Could not read the technique" tone="error">
          {loaded.error}
        </Notice>
      ) : loaded.technique ? (
        <>
          <TechniqueSummary technique={loaded.technique} />
          <AtomicTestPicker tests={loaded.technique.tests} platform={platform} />
        </>
      ) : (
        <p className="flex items-center gap-2 text-sm text-muted">
          <Loader2 className="h-4 w-4 animate-spin" />
          Reading {technique}…
        </p>
      )}
    </section>
  );
}

function useAtomicIndex(repository: string, branch: string) {
  const [data, setData] = useState<AtomicIndexView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await listAtomics(repository || undefined, branch || undefined));
      setError(null);
    } catch (err) {
      setData(null);
      setError(err instanceof Error ? err.message : "Could not read the atomics index.");
    } finally {
      setLoading(false);
    }
  }, [repository, branch]);

  useEffect(() => {
    void load();
  }, [load]);

  return { data, error, loading };
}

export function tacticLabel(tactic: string): string {
  return tactic
    .split("-")
    .map((word) => (word === "and" ? word : word.charAt(0).toUpperCase() + word.slice(1)))
    .join(" ");
}
