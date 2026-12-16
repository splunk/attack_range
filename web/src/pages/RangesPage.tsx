import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { listRanges } from "@/api/client";
import { Button } from "@/components/ui/Button";
import { SelectInput, TextInput } from "@/components/ui/Field";
import { Notice } from "@/components/ui/Notice";
import { Page } from "@/components/ui/Page";
import { EmptyState, Loading } from "@/components/ui/StateMessage";
import { useAsync } from "@/hooks/useAsync";
import { RangeTable } from "@/components/ranges/RangeTable";

const STATES = [
  "created",
  "building",
  "wait_for_vpn",
  "built",
  "build_failed",
  "destroying",
  "destroy_failed",
];

export function RangesPage() {
  const [query, setQuery] = useState("");
  const [params] = useSearchParams();
  const [provider, setProvider] = useState(params.get("provider") ?? "");
  const [state, setState] = useState(params.get("state") ?? "");
  const listed = useAsync(() => listRanges(false), []);

  const needle = query.trim().toLowerCase();
  const rows = (listed.data?.ranges ?? []).filter((range) => {
    if (provider && range.provider !== provider) return false;
    if (state && range.state !== state) return false;
    if (!needle) return true;
    return `${range.name} ${range.id} ${range.location} ${range.user_name}`.toLowerCase().includes(needle);
  });

  return (
    <Page
      title="Ranges"
      description="Ranges registered on this machine. A successful destroy deletes the range folder."
      actions={
        <Link to="/ranges/new">
          <Button>Build a range</Button>
        </Link>
      }
    >
      <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_10rem_12rem]">
        <TextInput
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Filter by name, id, or location"
          aria-label="Filter ranges"
        />
        <SelectInput value={provider} onChange={(event) => setProvider(event.target.value)} aria-label="Provider">
          <option value="">All providers</option>
          <option value="aws">AWS</option>
          <option value="azure">Azure</option>
          <option value="gcp">GCP</option>
          <option value="vmware">VMware</option>
        </SelectInput>
        <SelectInput value={state} onChange={(event) => setState(event.target.value)} aria-label="State">
          <option value="">All states</option>
          {STATES.map((item) => (
            <option key={item} value={item}>
              {item.replaceAll("_", " ")}
            </option>
          ))}
        </SelectInput>
      </div>

      {listed.error ? (
        <Notice title="Ranges are unavailable" tone="error">
          <p>{listed.error}</p>
          <Button className="mt-3" variant="secondary" onClick={listed.reload}>
            Retry
          </Button>
        </Notice>
      ) : null}
      {listed.loading && !listed.data ? <Loading label="Loading ranges" /> : null}
      {listed.data && listed.data.ranges.length === 0 ? (
        <EmptyState
          title="No ranges on this machine"
          action={
            <Link to="/ranges/new">
              <Button>Build a range</Button>
            </Link>
          }
        >
          A build registers a new range and starts creating its infrastructure.
        </EmptyState>
      ) : null}
      {listed.data && listed.data.ranges.length > 0 ? <RangeTable rows={rows} /> : null}
    </Page>
  );
}
