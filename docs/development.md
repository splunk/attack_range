[Docs](README.md)

# Develop

This page is for people who change Attack Range itself. To contribute, also read [CONTRIBUTING.md](CONTRIBUTING.md).

## Set up

```bash
git clone https://github.com/splunk/attack_range.git
cd attack_range
uv sync                              # Python 3.13, dependencies, and dev tools
git config core.hooksPath hooks      # keeps local template values out of commits
uv run pytest                        # unit tests
```

The tests use a temporary home folder and never touch `~/.attack_range`. The `terraform validate` tests download the Terraform providers, and they are skipped when Terraform is not installed. Tests marked `e2e` deploy real infrastructure. Run them only on purpose:

```bash
uv run pytest -m "not e2e"
```

The web console is a React and TypeScript app in `web/`, built with Vite:

```bash
uv run attack-range-api              # API on 127.0.0.1:8000
cd web && npm install && npm run dev # console on http://localhost:5173, /api goes to the API
npm run build                        # type check and production build
```

## Code layout

The Python code follows a clean architecture. Use cases depend only on abstract ports. The CLI and the API wire in the concrete implementations with [dependency-injector](https://python-dependency-injector.ets-labs.org/).

| Package | Contents |
|---|---|
| [`attack_range/domain`](../attack_range/domain) | Pydantic models of the six document kinds, `RangeRecord`, the `RangeState` state machine, and reference parsing |
| [`attack_range/application`](../attack_range/application) | `CyberRange` and its consistency checks, and the ports: `CyberRangeRepository`, `RangeStore`, `RangeDocuments`, `Provisioner`, `GuestProvisioner`, `ServiceDeployer`, `Operator`, `ProvisionLog` |
| [`attack_range/use_cases`](../attack_range/use_cases) | `Build`, `Update`, `Share`, `Reprovision`, `Stop`, `Destroy`, image upload and delete, `ListRanges`, `GetRange`, `PruneRanges`, `FailStaleBuilds` |
| [`attack_range_infrastructure`](../attack_range_infrastructure) | The home folder and YAML storage, `TerraformProvisioner` with one renderer per provider and the state backends, `AnsibleGuestProvisioner`, the WireGuard gateway, managed service deployers, and Azure image upload |
| [`cli`](../cli) | Argument parsing, the dependency-injection container (`cli/container.py`), console presenters, and command logs |
| [`api`](../api) | Flask OpenAPI app, request and response models, and the service layer that runs commands in the background |
| [`web`](../web) | The web console |
| [`ansible_roles`](../ansible_roles) | Roles that templates use, cloned from GitHub at build time |
| [`templates`](../templates) | Bundled templates |
| [`tests`](../tests) | Unit tests, Terraform rendering tests, and `terraform validate` of the generated code |

### How a build flows

1. `FileCyberRangeRepository` reads the template, replaces `$USER$` and `$PASSWORD$`, and parses the documents.
2. `CyberRange` checks that they fit together: references, addresses, bindings, and locations.
3. `Build` registers a `RangeRecord`, copies the documents into the range folder with `FileRangeDocuments`, and moves the record to `building`.
4. `TerraformProvisioner` renders Terraform code with the provider's renderer, adds the WireGuard gateway, and runs `terraform init` and `apply`.
5. `provision_guests` asks `AnsibleGuestProvisioner` to configure the gateway, waits for the operator to connect the VPN, fills in `${server...}` and `${service...}` references, and provisions the servers.
6. `deploy_services` publishes managed service content, with `${output...}` references filled in.
7. The record moves to `built` with the servers' addresses and outputs.

## Extending

**A new provisioner.** To generate something other than Terraform, such as Bicep, implement `Provisioner` (`render`, `plan`, `apply`, `destroy`, `clean`) and register it in [`cli/container.py`](../cli/container.py).

**A different range store.** To keep range records in a database instead of YAML files, implement `RangeStore` (`create`, `get`, `update`, `list`, `delete`), and `RangeDocuments` if the documents should move too. Swap them in the container.

**A new provider.** Add a `Provider` literal, the provider's binding specs in `network_binding.py` and `server_binding.py`, and a renderer under `attack_range_infrastructure/terraform/renderers/`. Add a state backend in `terraform/backends.py`, and a WireGuard binding in `config/wireguard/` if the provider gets a gateway.

### Adding a managed service type

1. Add a spec class with a new `type` literal in `attack_range/domain/entities/managed_service.py` and put it in the `ManagedServiceSpec` union.
2. Add a `realize` value to the binding and list it in `REALIZERS` and `SERVICE_ATTRIBUTES` in `managed_service_binding.py`.
3. Add a Terraform realizer under `attack_range_infrastructure/terraform/renderers/services/` and register it in `REALIZERS` there, keyed by `(provider, realize)`.
4. If the service has content to publish, add a deployer under `attack_range_infrastructure/services/` and register it in `ContentServiceDeployer`.

## Working on Ansible roles

Templates clone roles from GitHub, so a change in `ansible_roles/` has no effect until it is pushed. To test one:

1. Push the change to a branch of your fork.
2. Point the step at it: `repository: https://github.com/<you>/attack_range` and `revision: <branch>`.
3. Run the role on a built range with `attack-range update change <RANGE_ID> <server file>`, or with `attack-range provision <RANGE_ID> <server>` once the documents point at your branch.

Each role needs a `README.md` with its variables, `defaults/main.yml` with every variable, and `meta/main.yml`.

## Keeping local values out of commits

Some template fields hold values that work only in one account, such as Azure image ids. [`commit-replacements.yaml`](../commit-replacements.yaml) lists such fields with neutral values:

```yaml
files:
  - path: templates/azure/ar_azure_cisco_lab/fmc.server-binding.azure.yaml
    set:
      spec.azure.imageId: /subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/images/providers/Microsoft.Compute/images/cisco-fmc
```

With `git config core.hooksPath hooks`, the pre-commit hook writes the neutral value into the staged file and leaves your working copy unchanged.

## Writing docs

The docs are plain Markdown in `docs/`, read directly on GitHub. [docs/README.md](README.md) is the table of contents. Add a new page there.

- Link to other pages and to repository files with relative paths, such as `[Templates](templates.md)` or `[cli/main.py](../cli/main.py)`.
- Use GitHub alerts (`> [!NOTE]`, `> [!TIP]`, `> [!WARNING]`) for asides.
- Start each page with the breadcrumb line that the other pages use.
