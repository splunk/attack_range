# CLAUDE.md: building Attack Range templates

This file tells AI agents how to help build new **templates** for Attack Range. A template is a folder of YAML documents that describes a lab: its network, its servers, and the Ansible roles that configure them. Read this file before you create or change anything under `templates/` or `ansible_roles/`.

The full schema lives in [docs/reference/](docs/reference/README.md). This file covers what you need most often, and links there for the rest.

## How Attack Range builds a range

1. It loads every `*.yaml`/`*.yml` document in the template folder and validates them (pydantic models in `attack_range/domain/entities/`).
2. It turns the documents into Terraform and creates the network, the servers, and a WireGuard VPN gateway on AWS, Azure, or GCP.
3. Ansible runs on the controller (the API container, or the machine running the CLI). It reaches each server's private address through the VPN, over SSH or WinRM, and runs the server's `provisioning` steps. Each step runs one role. Servers run in parallel unless `after` orders them (`attack_range_infrastructure/guests.py`).
4. Managed services, such as a static website, are deployed last, so they can read values that the roles published.

A server is whatever its roles make it. There are no fixed server types.

## Workflow for a new template

1. **Clarify the lab.** Ask for the provider (`aws`, `azure`, `gcp`), the servers and their OS, what software each server runs, which logs go to Splunk, and which attacks the lab should support. Ask only for what you can't infer.
2. **Start from the closest bundled template.** Copy it rather than writing from scratch (see [Bundled templates](#bundled-templates)). Keep its network, the Splunk server, and the Windows bootstrap unless the user wants something else.
3. **Find roles for each piece of software.** Follow the [role selection order](#choosing-ansible-roles). Search Ansible Galaxy with the `ansible-galaxy` MCP server before you write any new role.
4. **Write the documents.** Use one file per document, named `<name>.<kind>.<provider>.yaml` (see [Folder layout](#folder-layout)). Add a `template.yaml` with `name`, `description`, a new `id` (`uuidgen | tr A-Z a-z`), today's `date`, and optional `references` (links, such as the DFIR Report case the lab rebuilds) (see [docs/templates.md](docs/templates.md#templateyaml)).
5. **Validate** the template offline (see [Validating](#validating)), and fix every error.
6. **Document it.** For a bundled template, add a row to the provider's table in [docs/templates.md](docs/templates.md). For a new role, add a section to [docs/ansible-roles.md](docs/ansible-roles.md).
7. **Tell the user what you couldn't verify**: a Galaxy role you haven't seen run, a marketplace image that needs terms accepted, a licensed package they must download into `apps/`.

Don't run `attack-range build`, which creates cloud resources that cost money, unless the user asks you to.

## Choosing Ansible roles

Use the first option that fits:

1. **A bundled Attack Range role** from [`ansible_roles/`](ansible_roles) when it already does the job (Windows logging, AD, Guacamole, Atomic Red Team, and so on). See the [role table](#bundled-roles).
2. **A role from Ansible Galaxy**, found with the `ansible-galaxy` MCP server. Galaxy has two kinds, and you should search both:
   - **roles inside collections** (`namespace.collection.role`), such as `devsec.hardening.ssh_hardening`
   - **standalone roles** (`namespace.role`), such as `geerlingguy.docker`. Many popular roles exist only in this form.

   Choose by fit, supported platforms, maintenance (recent releases), downloads, and documentation grade. Prefer well-known namespaces (`community`, `ansible`, vendor namespaces, `devsec`, `geerlingguy`) over one-off ones. When two candidates are equally good, take the standalone role: a template references it more simply (see below).
3. **A new role in `ansible_roles/attack_range_<name>/`**, only when nothing on Galaxy fits or the existing roles need too much glue. Write it with the `write-content` skill, and check it with `ansible-lint` and the `ansible-zen` skill. The skills aren't in git. If they are missing, ask the user to run `npx skills install -a claude-code`, as [docs/ai-assisted-templates.md](docs/ai-assisted-templates.md#install-the-skills) describes. Give it a README, `defaults/main.yml`, `meta/main.yml`, and `meta/argument_specs.yml`. Prefix its variables with `ar_<name>_`.

A thin new role that wraps a Galaxy role is fine when the Galaxy role needs Attack Range-specific steps, such as forwarding its logs to Splunk.

### Searching Galaxy with the MCP server

The server is in [`mcp-servers/galaxy`](mcp-servers/galaxy/README.md). It is registered for this project in [`.mcp.json`](.mcp.json) as `ansible-galaxy`, and reads the public Galaxy API, so it needs no credentials. If its tools aren't available, the server needs approval: run `/mcp` in Claude Code, or check `claude mcp get ansible-galaxy`.

Search both kinds of role with the same keywords, and use the tools in this order:

| Step | Collection roles | Standalone roles | Why |
|---|---|---|---|
| Find candidates | `search_collections(keywords)` | `search_roles(keywords)` | Search by product name ("mysql", "nginx", "wazuh", "splunk"). Use one or two words: `search_roles` needs every word to match. For collections, check `content_counts.role` > 0 and `deprecated: false`. For roles, results are sorted by downloads. Check `latest_version` and `updated`. |
| List roles | `get_collection_roles(collection)` | (not needed) | See which roles the collection ships. |
| Read the contract | `get_role_spec(role, collection)` | `get_standalone_role_spec(role)` | Inputs (`argument_specs`, `defaults`), dependencies, **platforms** (does it support the server's OS, and Windows when needed?), facts it sets, and its README. |
| Check quality | `grade_collection(collection)` | `documentation` in the spec | Prefer grade A to C. A role without `argument_specs` is harder to configure correctly. Many good standalone roles score low only because they lack `argument_specs`, so read their README and `defaults`. |
| Check modules | `get_module_spec(module)` | (not available) | When you write tasks of your own that call a collection's modules. |

Tell the user which candidates you found and why you picked one: its platforms, grade, downloads, and the variables the template sets.

### Referencing a collection role in a template

A provisioning step's `role` accepts **at most one dot** (`^[\w-]+(\.[\w-]+)?$`). You can't write the FQCN `namespace.collection.role`, and a step without `repository` is installed with `ansible-galaxy install <role>`, which installs standalone roles only. To use a role from a collection, clone the collection's git repository and point at the role inside it, and also install the collection so that the role's modules and plugins resolve:

```yaml
provisioning:
  - type: ansible
    role: mysql_hardening                         # name the role is installed as; keep it unique in the template
    repository: https://github.com/dev-sec/ansible-collection-hardening
    revision: <tag>                               # git tag matching the Galaxy version you inspected
    rolePath: roles/mysql_hardening
    collections:
      - devsec.hardening                          # the collection itself, for its modules and plugins
      - community.mysql                           # and the dependencies get_role_spec listed
    vars: {}                                      # variables from get_role_spec's argument_specs/defaults
```

- The repository URL is usually in the role's README (from `get_role_spec`), or on the collection's Galaxy page: `https://galaxy.ansible.com/ui/repo/published/<namespace>/<collection>/`.
- Pin `revision` to a tag. `collections` can't pin a version and always installs the latest, so the cloned tag should match the latest Galaxy version.
- Read the role's tasks for short module names that rely on the collection context, and for calls to sibling roles. Both can break when the role runs outside its collection.
- One role name can't be used with two different `repository`/`revision`/`rolePath` values in the same range.

### Referencing a standalone role in a template

A standalone role needs only its name. Attack Range installs it with `ansible-galaxy install`, together with the dependencies in its `meta/main.yml`:

```yaml
  - type: ansible
    role: geerlingguy.docker
    vars:
      docker_users: [ubuntu]                      # variables from get_standalone_role_spec
```

This form installs the **latest** release at build time, and a step has no field to pin a version. To pin one, clone the role's repository at the release tag instead (the `repository` and `version` come from `get_standalone_role_spec`):

```yaml
  - type: ansible
    role: geerlingguy.docker
    repository: https://github.com/geerlingguy/ansible-role-docker
    revision: 8.0.1
```

A cloned role's `meta/main.yml` dependencies aren't installed. Pin this way only when `dependencies` is empty, or add each dependency as an earlier step.

## The configuration language

Every document has `apiVersion: v0.1`, a `kind`, `metadata.name`, and a `spec`. The rules:

- Keys are camelCase. Unknown keys are invalid. The snake_case form is accepted too (`ami_name_filter`), and some bundled templates use it.
- Names match `[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?`: no underscores, no leading or trailing hyphen.
- Every document names the documents it refers to, and validation checks that they exist.
- A buildable template binds **exactly one provider**. Keep one template per provider, as the bundled templates do.

| Kind | One per | Says | Reference |
|---|---|---|---|
| `Network` | template | Address space, zones, segments, gateways, reachability, routes, perimeter, filters | [network.md](docs/reference/network.md) |
| `NetworkBinding` | provider | Which provider resources realize the network | [network-binding.md](docs/reference/network-binding.md) |
| `Server` | machine | Login, interfaces, bootstrap, provisioning steps, services | [server.md](docs/reference/server.md) |
| `ServerBinding` | machine and provider | Instance type, image, disk | [server-binding.md](docs/reference/server-binding.md) |
| `ManagedService` | hosted service | A non-guest resource, so far only `static-site` | [managed-service.md](docs/reference/managed-service.md) |
| `ManagedServiceBinding` | service and provider | The provider offering that hosts it | [managed-service-binding.md](docs/reference/managed-service-binding.md) |

### Network

The bundled network, named `ar`, is the default to reuse:

```yaml
apiVersion: v0.1
kind: Network
metadata:
  name: ar
spec:
  addressSpace: { cidr: 10.0.0.0/16 }
  zones:
    - { name: edge, exposure: internet }      # internet | private | isolated
    - { name: private, exposure: private }
  segments:
    - { name: public, zone: edge, cidr: 10.0.1.0/24 }
    - { name: mgmt, zone: private, cidr: 10.0.2.0/24, filters: [internal] }
  gateways:
    - { name: internet, type: internet, attach: public }
    - { name: egress, type: nat, attach: public, serves: [mgmt] }
  reachability:
    - { from: mgmt, to: internet, via: egress }
  perimeter:
    sources: [0.0.0.0/0]                      # outside sources allowed into internet segments
  filters:
    - name: internal
      rules:
        - { direction: ingress, protocol: any, sources: [10.0.0.0/16] }
        - { direction: egress, protocol: any, destinations: [0.0.0.0/0] }
```

- `routes` (`from`, `prefix`, `via: <server interface address>`) put an appliance such as a firewall in the path. See `templates/azure/ar_azure_cisco_lab`.
- A server that needs a public address goes on an `internet` segment with `public: true` on its interface, plus a filter that opens its ports (see the `matomo` server in `ar_aws_dfir_lab_bengal_seo`).

### NetworkBinding

`realize` maps network functions to provider resources. Every binding in a template uses the same `location`.

| Function | AWS | Azure | GCP |
|---|---|---|---|
| `network` | `vpc` | `virtual-network` | `vpc-network` |
| `segment` | `subnet` | `subnet` | `subnetwork` |
| `internet` | `internet-gateway` | (omit) | `internet-gateway` |
| `nat` | `nat-gateway` | `nat-gateway` | `cloud-nat` |
| `filter` | `security-group` | `network-security-group` | `firewall-rule` |
| Required block | (none) | `azure.resourceGroup` | `gcp.project` (optional) |

Bundled locations: `eu-west-2` (AWS), `westeurope` (Azure), `europe-west2` (GCP). Copy the `tags` block from a bundled binding.

### Server

```yaml
apiVersion: v0.1
kind: Server
metadata:
  name: win                                    # also the hostname
spec:
  network: ar
  access:                                      # how Ansible connects
    username: Administrator                    # Linux: ubuntu, kali, ... (uses the range SSH key)
    password: $PASSWORD$                       # with winrm → WinRM; Azure Windows uses AzureAdmin
    winrm: { port: 5985, scheme: http, transport: basic, certValidation: ignore, timeoutSeconds: 1800 }
  bootstrap:
    userData: win.ps1                          # built-in: enables WinRM. Other names come from user-data/
  interfaces:
    - { name: eth0, segment: mgmt, address: 10.0.2.11 }   # or address: auto; GCP allows one interface
  provisioning:
    - type: ansible
      role: attack_range_windows
      repository: https://github.com/splunk/attack_range
      revision: ar_v6
      rolePath: ansible_roles/attack_range_windows
      after: [splunk]                          # wait for these servers to finish
      collections: [ansible.windows]
      vars:
        attack_range_windows_password: $PASSWORD$
        attack_range_windows_splunk_ip: 10.0.2.10
  services:                                    # links shown in the web console; installs nothing
    - { name: Remote Desktop, scheme: rdp, username: Administrator, password: $PASSWORD$ }
```

Provisioning step fields: `role`, `repository`, `revision`, `rolePath`, `vars`, `collections`, `groups` (inventory groups, not `all`/`ungrouped`), `environment`, `after`, `connection: local` (run on the controller, for appliances configured over an API), and `outputs` (keys of the `ar_outputs` fact the role sets). `type: python` steps pass validation but don't run in v6, so don't use them.

### ServerBinding

```yaml
apiVersion: v0.1
kind: ServerBinding
metadata:
  name: win-aws
spec:
  server: win
  provider: aws
  location: eu-west-2
  realize: { server: instance, interface: network-interface }   # add public: elastic-ip for public interfaces
  aws:
    instanceType: t3.large
    amiNameFilter: Windows_Server-2022-English-Full-Base-*
    amiOwner: "801119661308"
    rootVolume: { sizeGiB: 60, type: gp3 }
```

| | AWS | Azure | GCP |
|---|---|---|---|
| `realize.server` / `.public` | `instance` / `elastic-ip` | `virtual-machine` / `public-ip` | `compute-instance` / `external-ip` |
| Size | `aws.instanceType` | `azure.size` | `gcp.machineType` |
| Image | `ami`, or `amiNameFilter` + `amiOwner` | `image{publisher,offer,sku,version}`, `imageId`, or `imagePublisher`/`imageOffer`/`imageSku`; `plan` for third-party images | `image`, or `imageProject` + `imageFamily` |
| Disk | `rootVolume{sizeGiB,type}` | `osDisk{sizeGiB,storageAccountType}` | `bootDisk{sizeGiB,type}` |

Copy image settings from a bundled binding for the same OS on the same provider instead of guessing them. Ubuntu 22.04 on AWS: `ubuntu/images/hvm-ssd/ubuntu-jammy-22.04-amd64-server-*`, owner `"099720109477"`.

### Placeholders and references

| Token | Value | Allowed in |
|---|---|---|
| `$USER$`, `$PASSWORD$` | From `config.yaml` | Any document and bootstrap file |
| `${server.<name>.privateIp}`, `${server.<name>.publicIp}` | A server's address | `provisioning[].vars`, `provisioning[].environment`, `services[].host`, `render.vars` |
| `${service.<name>.<attribute>}` | A managed service attribute, such as `url` | Same as above |
| `${output.<server>.<key>}` | A key of the `ar_outputs` fact a role published | `services[].host` and ManagedService `render.vars` only, **not** in provisioning |

Servers can't read each other's outputs. Coordinate them with `after` and fixed addresses. A string that is exactly one reference keeps its type, so a number stays a number.

### Folder layout

```text
templates/<provider>/ar_<provider>_<name>/      # bundled; users' own templates go in ~/.attack_range/templates/<name>/
├── template.yaml                               # name, description, id (new UUID), date; not a document
├── ar.network.yaml
├── ar.network-binding.<provider>.yaml
├── <server>.server.yaml
├── <server>.server-binding.<provider>.yaml
├── <service>.managed-service.yaml              # optional
├── <service>.managed-service-binding.<provider>.yaml
├── user-data/                                  # bootstrap files the servers name
└── content/<service>/                          # static-site files
```

Template names you save in `~/.attack_range/templates/` are 1 to 63 lowercase letters, digits, or hyphens.

## Bundled templates

| Template (in `templates/<provider>/`) | Servers | Start here for |
|---|---|---|
| `ar_<p>_splunk_minimal` | `splunk` | Linux-only labs |
| `ar_<p>_splunk_windows` | `splunk`, `win` | Windows endpoint labs with Guacamole RDP |
| `ar_<p>_splunk_windows_domain` | `splunk`, `win-dc`, `win` | Active Directory labs |
| `ar_<p>_splunk_enterprise_security` | `splunk` with ES | Labs that need ES (the user must put the ES package in `apps/`) |
| `ar_<p>_dfir_lab_apache_active_mq` | `splunk`, `dc`, `activemq`, `backup`, `kali` | Multi-server labs with a vulnerable service and an attacker box |
| `ar_<p>_dfir_lab_bengal_seo` | `splunk`, `win`, `matomo`, `kali`, `website` | Public servers, managed services, role outputs |
| `azure/ar_azure_cisco_lab` | `splunk`, `fmc`, `ftd`, `win` | Appliances, `connection: local`, `routes`, custom images |

Address conventions on `mgmt`: `10.0.2.10` is Splunk, then `.11`, `.12`, ... for the other servers. `.1` is the router and can't be used.

## Bundled roles

All are referenced with `repository: https://github.com/splunk/attack_range`, `revision: ar_v6`, `rolePath: ansible_roles/<role>`. Each role's README lists its variables, and [docs/ansible-roles.md](docs/ansible-roles.md) summarizes them.

| Role | Target | Does |
|---|---|---|
| `splunk` (repo `splunk/ansible-role-for-splunk`, `revision: v2.2.0`, `rolePath: roles/splunk`) | Ubuntu | Installs Splunk (`deployment_task: check_splunk.yml`, groups `full`, `search`), then deploys apps from S3 (`configure_apps.yml`). Copy both steps from a bundled `splunk.server.yaml`. |
| `attack_range_windows` | Windows | Turns off Defender, enables logging, installs Sysmon, the UF, and ART |
| `attack_range_domain_controller` | Windows | Creates the `attackrange.local` forest |
| `attack_range_domain_join` | Windows | Joins the domain. Use with `after: [<dc>]`. |
| `attack_range_guacamole` | Ubuntu | Browser RDP and SSH |
| `attack_range_atomic_red_team` | Windows, Linux | Runs Atomic Red Team techniques |
| `attack_range_activemq`, `attack_range_veeam`, `attack_range_matomo` | various | Lab-specific software |
| `attack_range_cisco_fmc` | controller | Configures FMC and FTD over the REST API |
| `attack_range_splunk_syslog`, `attack_range_enterprise_security` | Splunk server | Syslog inputs, Enterprise Security |

Templates clone roles from GitHub. A new or changed role under `ansible_roles/` takes effect only after it is pushed to the branch or fork that `revision` and `repository` name. Tell the user this.

## Things to get right

- **Let the VPN gateway in.** Ansible connects from inside the address space. A segment with filters needs a rule that admits `10.0.0.0/16`. A segment without filters admits nothing.
- **Private segments need NAT** (a `nat` gateway plus a `reachability` entry), or roles can't download packages.
- **Send logs to Splunk.** A new Linux or Windows server should forward its logs. On Windows, run `attack_range_windows` first. On Linux, install the UF with a Galaxy role or a small wrapper role, and point it at `10.0.2.10:9997`.
- **Windows** needs `access.password` + `access.winrm`, `bootstrap.userData: win.ps1`, and roles and collections that support Windows (`ansible.windows`, `community.windows`, `microsoft.ad`). On Azure the admin user is `AzureAdmin`.
- **GCP** servers have exactly one interface. GCP has no Kali image, so copy the `kali` server and `kali.gcp.sh` from a GCP template.
- **Marketplace images** (Kali on AWS and Azure, Cisco) need a one-time subscription or terms acceptance. Say so in your summary.
- **Roles that need files on the controller**, such as licensed packages, read them from `/app/apps` (`apps/` in the checkout).
- **Account-specific values**, such as Azure image ids, belong in [`commit-replacements.yaml`](commit-replacements.yaml), so the pre-commit hook keeps them out of git.
- **Never hard-code passwords.** Use `$PASSWORD$`.

## Validating

Load the template the way `build` does. This runs the full validation (schema, names, addresses, references, bindings) without touching a cloud:

```bash
uv run python -c "
from pathlib import Path
from attack_range_infrastructure.storage.file_cyber_range_repository import FileCyberRangeRepository
r = FileCyberRangeRepository().load(Path('templates/aws/ar_aws_my_lab'), 'aws')
print('valid:', r.name, [s.metadata.name for s in r.servers])
"
```

Validation doesn't check that roles exist or that their variables are right. Check those against `get_role_spec` or `get_standalone_role_spec` and the role's README. Lint new roles with `ansible-lint`. Run `uv run pytest -m "not e2e"` when you change Python code.

## Further reading

- [docs/templates.md](docs/templates.md): writing templates and the bundled templates
- [docs/provisioning.md](docs/provisioning.md): steps, order, results, outputs, bootstrap
- [docs/networking.md](docs/networking.md): the VPN, perimeter, and filters
- [docs/reference/](docs/reference/README.md): every field of every kind
- [docs/cli.md](docs/cli.md): `build`, `update`, `provision`, `--set`
