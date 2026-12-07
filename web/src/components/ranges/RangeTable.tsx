import { Link } from "react-router-dom";

import type { RangeSummary } from "@/api/types";
import { DataTable } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { Tooltip } from "@/components/ui/Tooltip";
import { formatWhen, shortId } from "@/lib/format";

export function RangeTable({ rows }: { rows: RangeSummary[] }) {
  return (
    <DataTable
      rows={rows}
      rowKey={(row) => row.id}
      empty="No ranges match."
      columns={[
        {
          id: "name",
          header: "Name",
          sortValue: (row) => row.name,
          cell: (row) => (
            <Link to={`/ranges/${row.id}`} className="font-medium text-primary">
              {row.name}
            </Link>
          ),
        },
        {
          id: "id",
          header: "Id",
          sortValue: (row) => row.id,
          cell: (row) => (
            <Tooltip content={row.id}>
              <span className="font-mono text-xs text-muted">{shortId(row.id)}</span>
            </Tooltip>
          ),
        },
        { id: "provider", header: "Provider", sortValue: (row) => row.provider, cell: (row) => row.provider },
        {
          id: "state",
          header: "State",
          sortValue: (row) => row.state,
          cell: (row) => <StatusBadge state={row.state} />,
        },
        { id: "location", header: "Location", sortValue: (row) => row.location, cell: (row) => row.location },
        {
          id: "updated",
          header: "Updated",
          sortValue: (row) => row.updated_at,
          cell: (row) => formatWhen(row.updated_at),
        },
      ]}
    />
  );
}
