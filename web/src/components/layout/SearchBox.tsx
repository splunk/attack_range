import { Search } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, listRanges, listTemplates } from "@/api/client";
import type { RangeSummary, TemplateSummary } from "@/api/types";
import { controlClass } from "@/components/ui/Field";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { cn } from "@/lib/cn";
import { templateHref } from "@/lib/format";

export function SearchBox() {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [ranges, setRanges] = useState<RangeSummary[]>([]);
  const [templates, setTemplates] = useState<TemplateSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  const loadedAt = useRef(0);
  const rootRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const listId = useId();

  useEffect(() => {
    function onPointer(event: MouseEvent) {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "/" && !event.metaKey && !event.ctrlKey && !event.altKey) {
        const target = event.target as HTMLElement | null;
        const typing = target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable);
        if (!typing) {
          event.preventDefault();
          inputRef.current?.focus();
        }
      }
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    window.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      window.removeEventListener("keydown", onKey);
    };
  }, []);

  function ensureLoaded() {
    if (Date.now() - loadedAt.current < 15000) return;
    loadedAt.current = Date.now();
    setError(null);
    Promise.all([listRanges(true), listTemplates()])
      .then(([rangeBody, templateBody]) => {
        setRanges(rangeBody.ranges);
        setTemplates(templateBody.templates);
      })
      .catch((err: unknown) => {
        loadedAt.current = 0;
        setError(err instanceof ApiError ? err.message : "Search is unavailable.");
      });
  }

  const needle = query.trim().toLowerCase();
  const rangeHits = needle
    ? ranges
        .filter((range) =>
          `${range.name} ${range.id} ${range.provider} ${range.state} ${range.location}`.toLowerCase().includes(needle),
        )
        .slice(0, 6)
    : [];
  const templateHits = needle
    ? templates
        .filter((template) => `${template.name} ${template.provider} ${template.network}`.toLowerCase().includes(needle))
        .slice(0, 6)
    : [];
  const show = open && needle.length > 0;

  function close() {
    setOpen(false);
    setQuery("");
  }

  return (
    <div ref={rootRef} className="relative min-w-0 flex-1" role="search">
      <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
      <input
        ref={inputRef}
        type="search"
        value={query}
        aria-label="Search ranges and templates"
        aria-expanded={show}
        aria-controls={listId}
        placeholder="Search ranges and templates"
        autoCapitalize="off"
        spellCheck={false}
        className={cn(controlClass, "pl-8")}
        onChange={(event) => {
          setQuery(event.target.value);
          setOpen(true);
          ensureLoaded();
        }}
        onFocus={() => {
          setOpen(true);
          ensureLoaded();
        }}
      />
      {show ? (
        <div id={listId} className="absolute z-30 mt-2 w-full overflow-hidden rounded-md border border-line bg-card">
          {error ? <p className="px-3 py-3 text-sm text-rose-300">{error}</p> : null}
          {!error && rangeHits.length === 0 && templateHits.length === 0 ? (
            <p className="px-3 py-3 text-sm text-muted">No ranges or templates match.</p>
          ) : null}
          {rangeHits.length > 0 ? (
            <section>
              <h2 className="px-3 pt-2 text-xs uppercase tracking-wide text-muted">Ranges</h2>
              <ul>
                {rangeHits.map((range) => (
                  <li key={range.id}>
                    <Link
                      to={`/ranges/${range.id}`}
                      onClick={close}
                      className="flex items-center justify-between gap-3 px-3 py-2 text-sm hover:bg-white/5"
                    >
                      <span className="truncate">{range.name}</span>
                      <StatusBadge state={range.state} />
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
          {templateHits.length > 0 ? (
            <section className="border-t border-line">
              <h2 className="px-3 pt-2 text-xs uppercase tracking-wide text-muted">Templates</h2>
              <ul>
                {templateHits.map((template) => (
                  <li key={template.name}>
                    <Link
                      to={templateHref(template.name)}
                      onClick={close}
                      className="flex items-center justify-between gap-3 px-3 py-2 text-sm hover:bg-white/5"
                    >
                      <span className="truncate">{template.name}</span>
                      <span className="text-xs text-muted">{template.provider}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
