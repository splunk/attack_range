import { useRef, type KeyboardEvent } from "react";

import { cn } from "@/lib/cn";

/** A plain-text editor for config files: monospace, no wrapping, with line numbers. */
export function CodeEditor({
  value,
  onChange,
  placeholder,
  disabled,
  invalid,
  className,
  "aria-label": ariaLabel,
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  disabled?: boolean;
  invalid?: boolean;
  className?: string;
  "aria-label"?: string;
}) {
  const gutter = useRef<HTMLDivElement>(null);
  const lines = Math.max(1, value.split("\n").length);

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // Tab inserts two spaces, the indentation YAML expects, instead of leaving the field.
    if (event.key !== "Tab" || event.shiftKey || event.metaKey || event.ctrlKey || event.altKey) return;
    event.preventDefault();
    const target = event.currentTarget;
    const { selectionStart, selectionEnd } = target;
    const next = `${value.slice(0, selectionStart)}  ${value.slice(selectionEnd)}`;
    onChange(next);
    requestAnimationFrame(() => {
      target.selectionStart = target.selectionEnd = selectionStart + 2;
    });
  }

  return (
    <div
      className={cn(
        "flex overflow-hidden rounded-md border bg-canvas font-mono text-xs leading-5 focus-within:border-primary",
        invalid ? "border-rose-400/60" : "border-line",
        disabled && "opacity-60",
        className,
      )}
    >
      <div
        ref={gutter}
        aria-hidden="true"
        className="select-none overflow-hidden border-r border-line py-2 pl-3 pr-2 text-right text-muted/50"
      >
        {Array.from({ length: lines }, (_, index) => (
          <div key={index}>{index + 1}</div>
        ))}
      </div>
      <textarea
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={onKeyDown}
        onScroll={(event) => {
          if (gutter.current) gutter.current.scrollTop = event.currentTarget.scrollTop;
        }}
        placeholder={placeholder}
        disabled={disabled}
        aria-label={ariaLabel}
        aria-invalid={invalid || undefined}
        spellCheck={false}
        autoCapitalize="off"
        autoCorrect="off"
        wrap="off"
        className="min-w-0 flex-1 resize-none bg-transparent px-3 py-2 text-ink placeholder:text-muted/60 focus:outline-none"
      />
    </div>
  );
}
