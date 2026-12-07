import { useEffect, type ReactNode } from "react";
import { ChevronLeft } from "lucide-react";
import { Link } from "react-router-dom";

export function Page({
  title,
  description,
  badge,
  meta,
  actions,
  back,
  children,
}: {
  title: string;
  description?: string;
  /** Shown next to the title, for example a status badge. */
  badge?: ReactNode;
  /** Shown under the title instead of the description. */
  meta?: ReactNode;
  actions?: ReactNode;
  back?: { to: string; label: string };
  children: ReactNode;
}) {
  useEffect(() => {
    document.title = `${title} · Attack Range`;
  }, [title]);

  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-6">
      <header className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          {back ? (
            <Link to={back.to} className="-ml-1 mb-1 inline-flex items-center gap-0.5 text-xs text-muted hover:text-ink">
              <ChevronLeft className="h-3.5 w-3.5" />
              {back.label}
            </Link>
          ) : null}
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h1 className="truncate text-xl font-semibold tracking-tight text-ink">{title}</h1>
            {badge}
          </div>
          {meta ? <div className="mt-2">{meta}</div> : null}
          {description && !meta ? <p className="mt-1 max-w-2xl text-sm leading-6 text-muted">{description}</p> : null}
        </div>
        {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
      </header>
      {children}
    </div>
  );
}
