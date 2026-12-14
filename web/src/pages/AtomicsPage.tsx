import { RefreshCw } from "lucide-react";
import { useState, type FormEvent } from "react";

import { AtomicExplorer } from "@/components/atomics/AtomicExplorer";
import { Button } from "@/components/ui/Button";
import { TextInput } from "@/components/ui/Field";
import { Page } from "@/components/ui/Page";

const DEFAULT_REPOSITORY = "https://github.com/redcanaryco/atomic-red-team";

/** Explore the MITRE ATT&CK techniques that have Atomic Red Team tests. */
export function AtomicsPage() {
  const [repository, setRepository] = useState("");
  const [branch, setBranch] = useState("");
  const [source, setSource] = useState({ repository: "", branch: "" });

  function onLoad(event: FormEvent) {
    event.preventDefault();
    setSource({ repository: repository.trim(), branch: branch.trim() });
  }

  return (
    <Page
      title="Atomics"
      description="Explore the MITRE ATT&CK techniques that have Atomic Red Team tests. Run them from a range's Adversary Simulation tab."
    >
      <form className="flex flex-wrap items-center gap-2" onSubmit={onLoad}>
        <TextInput
          aria-label="Atomic Red Team repository"
          value={repository}
          onChange={(event) => setRepository(event.target.value)}
          placeholder={DEFAULT_REPOSITORY}
          className="min-w-0 flex-1 basis-80"
          spellCheck={false}
        />
        <TextInput
          aria-label="Branch"
          value={branch}
          onChange={(event) => setBranch(event.target.value)}
          placeholder="master"
          className="w-40 font-mono"
          spellCheck={false}
        />
        <Button type="submit" variant="secondary">
          <RefreshCw className="h-4 w-4" />
          Load
        </Button>
      </form>
      <AtomicExplorer repository={source.repository} branch={source.branch} />
    </Page>
  );
}
