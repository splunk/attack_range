import type { ProvisionResult } from "@/api/types";
import { DataTable } from "@/components/ui/DataTable";
import { Notice } from "@/components/ui/Notice";
import { StatusBadge } from "@/components/ui/StatusBadge";

export function ProvisionResultView({ result }: { result: ProvisionResult }) {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Notice tone={result.success ? "success" : "error"} title={result.success ? "Completed" : "Did not complete"}>
          {result.error || result.action}
        </Notice>
      </div>
      {result.state ? (
        <div className="flex items-center gap-2 text-sm text-muted">
          <span>State</span>
          <StatusBadge state={result.state} />
        </div>
      ) : null}
      {result.changes.length > 0 ? (
        <DataTable
          minWidth="32rem"
          rows={result.changes}
          rowKey={(row) => `${row.action}-${row.kind}-${row.name}`}
          empty="No document changes."
          columns={[
            { id: "action", header: "Action", cell: (row) => row.action },
            { id: "kind", header: "Kind", cell: (row) => row.kind },
            { id: "name", header: "Name", cell: (row) => row.name },
            {
              id: "parameters",
              header: "Parameters",
              cell: (row) => row.parameters.join(", ") || "—",
            },
          ]}
        />
      ) : null}
      {result.output ? <Log title="Output" text={result.output} /> : null}
      {result.log.length > 0 ? <Log title="Log" text={result.log.join("\n")} /> : null}
    </div>
  );
}

function Log({ title, text }: { title: string; text: string }) {
  return (
    <section>
      <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">{title}</h3>
      <pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded-md border border-line bg-canvas p-3 font-mono text-xs leading-5 text-ink">
        {text}
      </pre>
    </section>
  );
}
