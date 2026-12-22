import * as TabsPrimitive from "@radix-ui/react-tabs";
import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

export const Tabs = TabsPrimitive.Root;

export function TabList({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <TabsPrimitive.List className={cn("flex gap-1 overflow-x-auto overflow-y-hidden shadow-[inset_0_-1px_0_theme(colors.line)]", className)}>
      {children}
    </TabsPrimitive.List>
  );
}

export function Tab({ value, children }: { value: string; children: ReactNode }) {
  return (
    <TabsPrimitive.Trigger
      value={value}
      className={cn(
        "inline-flex h-10 items-center gap-2 whitespace-nowrap border-b-2 border-transparent px-3 text-sm text-muted",
        "hover:text-ink data-[state=active]:border-primary data-[state=active]:text-ink",
      )}
    >
      {children}
    </TabsPrimitive.Trigger>
  );
}

export function TabPanel({
  value,
  children,
  className,
  keepMounted = false,
}: {
  value: string;
  children: ReactNode;
  className?: string;
  /** Keep the panel, and its state, while another tab is shown. */
  keepMounted?: boolean;
}) {
  return (
    <TabsPrimitive.Content
      value={value}
      forceMount={keepMounted ? true : undefined}
      className={cn("flex flex-col gap-6 pt-6 focus-visible:outline-none data-[state=inactive]:hidden", className)}
    >
      {children}
    </TabsPrimitive.Content>
  );
}

/** A small count shown next to a tab label. */
export function TabCount({ children }: { children: ReactNode }) {
  return <span className="rounded-full bg-white/5 px-1.5 text-[11px] leading-5 text-muted">{children}</span>;
}
