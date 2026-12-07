import { Download, FileCode2, FileWarning, Search } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/Button";
import { CopyButton } from "@/components/ui/CopyButton";
import { EmptyState } from "@/components/ui/StateMessage";
import { cn } from "@/lib/cn";

/** Browse the config files a range was built from, one at a time. */
export function ConfigBrowser({
  files,
  contents,
  onReload,
}: {
  files: string[];
  contents: Record<string, string>;
  onReload?: () => Promise<void> | void;
}) {
  const [reloading, setReloading] = useState(false);
  const [selected, setSelected] = useState<string | null>(files[0] ?? null);
  const [query, setQuery] = useState("");

  useEffect(() => {
    if (!selected || !files.includes(selected)) setSelected(files[0] ?? null);
  }, [files, selected]);

  const needle = query.trim().toLowerCase();
  const shown = useMemo(
    () => (needle ? files.filter((file) => file.toLowerCase().includes(needle)) : files),
    [files, needle],
  );

  if (files.length === 0) {
    return <EmptyState title="No config files">This range has no config files recorded on this machine.</EmptyState>;
  }

  const text = selected ? contents[selected] : undefined;

  return (
    <div className="grid overflow-hidden rounded-lg border border-line bg-card md:grid-cols-[17rem_minmax(0,1fr)]">
      <nav aria-label="Config files" className="flex min-w-0 flex-col border-b border-line bg-sidebar md:border-b-0 md:border-r">
        <div className="flex items-center justify-between gap-2 px-3 pb-2 pt-3">
          <h2 className="text-xs font-medium uppercase tracking-wide text-muted">Files</h2>
          <span className="text-xs text-muted">{files.length}</span>
        </div>
        {files.length > 6 ? (
          <div className="px-3 pb-2">
            <label className="flex h-8 items-center gap-2 rounded-md border border-line bg-canvas px-2 text-xs focus-within:border-primary">
              <Search className="h-3.5 w-3.5 shrink-0 text-muted" />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Filter files"
                aria-label="Filter files"
                className="min-w-0 flex-1 bg-transparent text-ink placeholder:text-muted focus:outline-none"
              />
            </label>
          </div>
        ) : null}
        <ul className="flex max-h-64 flex-col gap-0.5 overflow-y-auto px-2 pb-3 md:max-h-[36rem]">
          {shown.map((file) => {
            const active = file === selected;
            const { base, kind } = describe(file);
            return (
              <li key={file}>
                <button
                  type="button"
                  aria-current={active ? "true" : undefined}
                  onClick={() => setSelected(file)}
                  title={file}
                  className={cn(
                    "flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left",
                    active ? "bg-primary/10 text-ink" : "text-muted hover:bg-white/5 hover:text-ink",
                  )}
                >
                  <FileCode2 className={cn("h-3.5 w-3.5 shrink-0", active ? "text-primary" : "text-muted")} />
                  <span className="min-w-0 flex-1 truncate font-mono text-xs">{base}</span>
                  {kind ? (
                    <span
                      className={cn(
                        "shrink-0 rounded px-1.5 py-0.5 text-[10px] leading-none",
                        active ? "bg-primary/15 text-primary" : "bg-white/5 text-muted",
                      )}
                    >
                      {kind}
                    </span>
                  ) : null}
                </button>
              </li>
            );
          })}
          {shown.length === 0 ? <li className="px-2 py-3 text-xs text-muted">No file matches.</li> : null}
        </ul>
      </nav>

      <div className="flex min-w-0 flex-col">
        {selected ? (
          <>
            <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2.5">
              <div className="min-w-0">
                <p className="truncate font-mono text-sm text-ink">{selected}</p>
                {text !== undefined ? <p className="text-xs text-muted">{lineCount(text)} lines</p> : null}
              </div>
              {text !== undefined ? (
                <div className="flex items-center gap-1.5">
                  <CopyButton value={text} label={selected} showLabel />
                  <Button size="sm" variant="secondary" onClick={() => download(selected, text)}>
                    <Download className="h-3.5 w-3.5" />
                    Download
                  </Button>
                </div>
              ) : null}
            </header>
            {text === undefined ? (
              <div className="flex flex-1 flex-col items-center justify-center gap-2 px-6 py-16 text-center">
                <FileWarning className="h-5 w-5 text-muted" />
                <p className="text-sm text-muted">The contents of this file were not loaded.</p>
                {onReload ? (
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
                    {reloading ? "Loading…" : "Load contents"}
                  </Button>
                ) : null}
              </div>
            ) : (
              <CodeView text={text} yaml={/\.ya?ml$/i.test(selected)} />
            )}
          </>
        ) : null}
      </div>
    </div>
  );
}

function CodeView({ text, yaml }: { text: string; yaml: boolean }) {
  const lines = text.replace(/\n$/, "").split("\n");
  return (
    <div className="max-h-[36rem] overflow-auto bg-canvas/60">
      <table className="w-full border-collapse font-mono text-xs leading-5">
        <tbody>
          {lines.map((line, index) => (
            <tr key={index} className="hover:bg-white/[0.03]">
              <td className="w-px select-none whitespace-nowrap py-0 pl-4 pr-3 text-right align-top text-muted/50">
                {index + 1}
              </td>
              <td className="whitespace-pre-wrap break-all py-0 pr-4 align-top text-ink">
                {yaml ? highlightYaml(line) : line || " "}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Colours comments, keys, and list markers of one YAML line. */
function highlightYaml(line: string): ReactNode {
  if (line.trim() === "") return " ";
  if (/^\s*#/.test(line)) return <span className="text-muted">{line}</span>;
  if (/^\s*---\s*$/.test(line)) return <span className="text-muted">{line}</span>;
  const match = /^(\s*)(- )?([A-Za-z0-9_.\-/"']+)(:)(\s.*|$)/.exec(line);
  if (match) {
    const [, indent, dash, key, colon, rest] = match;
    return (
      <>
        {indent}
        {dash ? <span className="text-muted">{dash}</span> : null}
        <span className="text-sky-300">{key}</span>
        <span className="text-muted">{colon}</span>
        {value(rest)}
      </>
    );
  }
  const item = /^(\s*)(- )(.*)$/.exec(line);
  if (item) {
    const [, indent, dash, rest] = item;
    return (
      <>
        {indent}
        <span className="text-muted">{dash}</span>
        {value(rest)}
      </>
    );
  }
  return line;
}

function value(text: string): ReactNode {
  const comment = text.search(/\s#/);
  const body = comment >= 0 ? text.slice(0, comment) : text;
  const tail = comment >= 0 ? <span className="text-muted">{text.slice(comment)}</span> : null;
  const trimmed = body.trim();
  let tone = "text-amber-200";
  if (/^(true|false|null|~|yes|no)$/i.test(trimmed) || /^-?\d+(\.\d+)?$/.test(trimmed)) tone = "text-violet-300";
  return (
    <>
      <span className={tone}>{body}</span>
      {tail}
    </>
  );
}

/** "splunk.server-binding.aws.yaml" → base "splunk", kind "server-binding". */
export function describe(file: string): { base: string; kind: string | null } {
  const name = file.split("/").pop() ?? file;
  const parts = name.replace(/\.(ya?ml|json)$/i, "").split(".");
  if (parts.length < 2) return { base: name, kind: null };
  const folder = file.includes("/") ? `${file.slice(0, file.lastIndexOf("/"))}/` : "";
  return { base: `${folder}${parts[0]}`, kind: parts.slice(1).join(" · ") };
}

function lineCount(text: string): number {
  return text === "" ? 0 : text.replace(/\n$/, "").split("\n").length;
}

export function isDocumentFile(file: string): boolean {
  return !file.includes("/") && /\.(ya?ml|json)$/i.test(file);
}

function download(name: string, text: string) {
  const blob = new Blob([text], { type: "text/plain" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name.split("/").pop() || "config.yaml";
  link.click();
  URL.revokeObjectURL(url);
}
