import { Callout } from "@tremor/react";
import type { ReactNode } from "react";

export function Notice({
  title,
  tone,
  children,
}: {
  title: string;
  tone: "error" | "warning" | "success";
  children?: ReactNode;
}) {
  const color = tone === "error" ? "rose" : tone === "warning" ? "amber" : "emerald";
  return (
    <Callout title={title} color={color}>
      {children}
    </Callout>
  );
}
