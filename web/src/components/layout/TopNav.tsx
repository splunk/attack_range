import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { LogOut, Menu, Settings } from "lucide-react";
import { Link } from "react-router-dom";

import { SearchBox } from "@/components/layout/SearchBox";
import { useAuth } from "@/auth/AuthContext";

const itemClass =
  "flex cursor-pointer select-none items-center gap-2 rounded px-2 py-1.5 text-sm text-ink outline-none data-[highlighted]:bg-white/5";

export function TopNav({ onMenu }: { onMenu: () => void }) {
  const { user, logout } = useAuth();
  const initial = (user.trim()[0] || "?").toUpperCase();

  return (
    <header className="flex h-14 items-center gap-3 border-b border-line px-4">
      <button type="button" className="rounded-md p-1.5 text-muted hover:text-ink md:hidden" onClick={onMenu} aria-label="Open navigation">
        <Menu className="h-5 w-5" />
      </button>
      <div className="min-w-0 flex-1 md:mx-auto md:max-w-xl">
        <SearchBox />
      </div>
      <div>
        <DropdownMenu.Root>
          <DropdownMenu.Trigger className="flex items-center gap-2 rounded-md border border-line px-2 py-1 text-sm text-ink">
            <span className="grid h-6 w-6 place-items-center rounded-full bg-primary/15 text-xs font-medium text-primary">
              {initial}
            </span>
            <span className="hidden max-w-[8rem] truncate sm:inline">{user || "Signed in"}</span>
          </DropdownMenu.Trigger>
          <DropdownMenu.Portal>
            <DropdownMenu.Content
              align="end"
              sideOffset={8}
              className="z-50 min-w-44 rounded-md border border-line bg-card p-1"
            >
              <DropdownMenu.Item asChild>
                <Link to="/settings" className={itemClass}>
                  <Settings className="h-4 w-4 text-muted" />
                  Settings
                </Link>
              </DropdownMenu.Item>
              <DropdownMenu.Item className={itemClass} onSelect={logout}>
                <LogOut className="h-4 w-4 text-muted" />
                Log out
              </DropdownMenu.Item>
            </DropdownMenu.Content>
          </DropdownMenu.Portal>
        </DropdownMenu.Root>
      </div>
    </header>
  );
}
