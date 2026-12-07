import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";

import { useToast } from "@/components/ui/Toaster";
import { cn } from "@/lib/cn";

/** Copies a value to the clipboard and briefly shows a check mark. */
export function CopyButton({
  value,
  label,
  className,
  showLabel = false,
}: {
  value: string;
  label: string;
  className?: string;
  showLabel?: boolean;
}) {
  const toast = useToast();
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 1500);
    return () => window.clearTimeout(timer);
  }, [copied]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
    } catch {
      toast({ title: "Could not copy", tone: "error" });
    }
  }

  const Icon = copied ? Check : Copy;
  return (
    <button
      type="button"
      aria-label={`Copy ${label}`}
      title={`Copy ${label}`}
      onClick={() => void copy()}
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 rounded-md text-muted hover:bg-white/5 hover:text-ink",
        showLabel ? "h-8 border border-line px-2.5 text-xs font-medium text-ink" : "h-6 w-6 justify-center",
        className,
      )}
    >
      <Icon className={cn("h-3.5 w-3.5", copied && "text-primary")} />
      {showLabel ? (copied ? "Copied" : "Copy") : null}
    </button>
  );
}

/** Monospace text with a copy button that appears on hover or focus. */
export function CopyText({ value, label, className }: { value: string; label: string; className?: string }) {
  return (
    <span className={cn("group inline-flex min-w-0 items-center gap-1", className)}>
      <span className="truncate font-mono text-xs text-ink" title={value}>
        {value}
      </span>
      <CopyButton
        value={value}
        label={label}
        className="opacity-0 focus-visible:opacity-100 group-hover:opacity-100"
      />
    </span>
  );
}
