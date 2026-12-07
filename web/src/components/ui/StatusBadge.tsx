import { Badge } from "@tremor/react";

import { chartColor, stateLabel } from "@/lib/states";

export function StatusBadge({ state }: { state: string }) {
  return <Badge color={chartColor(state)}>{stateLabel(state)}</Badge>;
}
