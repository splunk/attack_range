import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

/** One headline figure with an icon, label, and optional hint. Place inside a <dl>. */
export function Stat({
  icon,
  label,
  value,
  hint,
  mono = false,
  tone,
}: {
  icon: ReactNode;
  label: string;
  value: ReactNode;
  hint?: string;
  mono?: boolean;
  tone?: "warning" | "ok";
}) {
  return (
    <div className="rounded-lg border border-line bg-card px-4 py-3">
      <dt className="flex items-center gap-1.5 text-xs text-muted">
        <span className={cn(tone === "warning" ? "text-amber-300" : tone === "ok" ? "text-primary" : "text-muted")}>
          {icon}
        </span>
        {label}
      </dt>
      <dd className={cn("mt-1.5 truncate text-lg font-semibold text-ink", mono && "font-mono text-base")}>{value}</dd>
      {hint ? <p className="text-xs text-muted">{hint}</p> : null}
    </div>
  );
}
