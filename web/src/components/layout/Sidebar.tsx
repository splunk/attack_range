import { Crosshair, HardDrive, Layers, LayoutDashboard, Server, Settings, type LucideIcon } from "lucide-react";
import { NavLink } from "react-router-dom";

import { Brand } from "@/components/ui/Brand";
import { cn } from "@/lib/cn";

const items: { to: string; label: string; icon: LucideIcon; end?: boolean }[] = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/ranges", label: "Ranges", icon: Server },
  { to: "/templates", label: "Templates", icon: Layers },
  { to: "/images", label: "Images", icon: HardDrive },
  { to: "/atomics", label: "Atomics", icon: Crosshair },
];

export function Sidebar({ className, onNavigate }: { className?: string; onNavigate?: () => void }) {
  return (
    <aside className={cn("flex w-60 shrink-0 flex-col bg-sidebar", className)}>
      <div className="border-b border-line px-4 py-4">
        <Brand />
      </div>
      <nav className="flex flex-1 flex-col gap-1 p-3" aria-label="Primary">
        {items.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(
                "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm",
                isActive ? "bg-primary/10 text-ink" : "text-muted hover:bg-white/5 hover:text-ink",
              )
            }
          >
            {({ isActive }) => (
              <>
                <item.icon className={cn("h-4 w-4", isActive && "text-primary")} />
                {item.label}
              </>
            )}
          </NavLink>
        ))}
      </nav>
      <div className="border-t border-line p-3">
        <NavLink
          to="/settings"
          onClick={onNavigate}
          className={({ isActive }) =>
            cn(
              "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm",
              isActive ? "bg-primary/10 text-ink" : "text-muted hover:bg-white/5 hover:text-ink",
            )
          }
        >
          <Settings className="h-4 w-4" />
          Settings
        </NavLink>
      </div>
    </aside>
  );
}
