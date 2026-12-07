import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

/** A bordered panel with an optional header row: icon, title, description, and actions. */
export function Card({
  title,
  description,
  icon,
  actions,
  children,
  className,
  bodyClassName,
}: {
  title?: ReactNode;
  description?: ReactNode;
  icon?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  const hasHeader = title || description || actions;
  return (
    <section className={cn("rounded-lg border border-line bg-card", className)}>
      {hasHeader ? (
        <header className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
          <div className="flex min-w-0 items-start gap-2.5">
            {icon ? <span className="mt-0.5 shrink-0 text-muted">{icon}</span> : null}
            <div className="min-w-0">
              {title ? <h2 className="text-sm font-medium text-ink">{title}</h2> : null}
              {description ? <p className="mt-0.5 text-xs leading-5 text-muted">{description}</p> : null}
            </div>
          </div>
          {actions ? <div className="flex shrink-0 items-center gap-1.5">{actions}</div> : null}
        </header>
      ) : null}
      {children !== undefined ? <div className={cn("p-4", bodyClassName)}>{children}</div> : null}
    </section>
  );
}
