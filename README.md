# Splunk Attack Range v6
![Attack Range Logo](docs/attack_range.png)

The Splunk Attack Range builds instrumented lab environments for detection development and testing. A range is described in a few provider-neutral YAML documents and realized on AWS, Azure, or Google Cloud (GCP) with Terraform.

📖 **Documentation:** [docs/README.md](docs/README.md)

> **Status:** v6 is a rewrite. The CLI, the REST API (`api/`), the web console (`web/`), and the Docker setup (`docker/`) run on the new code. Attack simulation is not ported yet.

---

## Quick start with Docker (recommended)

Docker runs the API and the web console together. The images contain Terraform, Ansible (with WinRM), the Azure CLI, and SSH, so you do not install them yourself. They do not contain the gcloud CLI or mount gcloud credentials, so build GCP ranges with the CLI on the host (see [Getting started without Docker](#getting-started-without-docker)).

**Prerequisites**

- [Docker](https://docs.docker.com/get-docker/) with Docker Compose v2
- Cloud credentials on the host: `aws configure` (or `aws sso login`) for AWS, `az login` for Azure. The containers mount `~/.aws` and `~/.azure`.
- The [WireGuard](https://www.wireguard.com/install/) app on the host, for AWS, Azure, and GCP ranges

**1. Build the images**

```bash
git clone <repo-url>
cd attack_range/docker
docker compose build
```

**2. Create your user name and password (first time only)**

The web console logs in with a user name and password, and the API needs an API key. Neither exists on a fresh install, and the API cannot create them before someone is logged in. Run `init` once, interactively, through the `cli` service:

```bash
docker compose run --rm cli init
```

It asks for a user name and a password, stores both in `~/.attack_range/config.yaml` on the host, and prints an API key. The user name is a lowercase letter followed by lowercase letters, digits, or hyphens (at most 32 characters, not ending in a hyphen). The password is at least 8 characters and includes a letter, a number, and a special character. Servers in your ranges use the same user name and password (`$USER$` and `$PASSWORD$` in templates), so pick a password you are fine using on lab machines.

Run the same command again later to replace the user name, password, and API key. `init` refuses while any range is in the `built` state. Destroy those ranges first.

**3. Start the API and the web console**

```bash
docker compose up -d
```

| URL | What |
|-----|------|
| [http://localhost:8080](http://localhost:8080) | Web console. Log in with the user name and password from step 2. |
| [http://localhost:8000/openapi/elements](http://localhost:8000/openapi/elements) | API docs. Send the API key in the `X-API-Key` header. |

The API reads `config.yaml` on every request, so if you run `init` while the containers are up you don't need to restart them.

**Everyday commands**

```bash
docker compose up -d                  # start the API and the web console
docker compose logs -f api            # follow the API output
docker compose down                   # stop both
docker compose build                  # rebuild after pulling new code (templates are mounted, so template edits don't need it)

# The CLI, with the same image and folders as the API
docker compose run --rm cli list
docker compose run --rm cli build aws/ar_aws_splunk_minimal
docker compose run --rm cli get <RANGE_ID>
docker compose run --rm cli destroy <RANGE_ID>
```

**Folders shared with the host**

| Host | Container | Purpose |
|------|-----------|---------|
| `~/.attack_range` | `/root/.attack_range` | Home folder: `config.yaml`, ranges, images, stored templates, logs |
| `~/.aws`, `~/.azure` | `/root/.aws`, `/root/.azure` | Cloud credentials |
| `templates/` | `/app/templates` (read-only) | Bundled templates |
| `custom_images/` | `/app/custom_images` (read-only) | VHDs for `upload azure`. Use paths like `/app/custom_images/win.vhd`. |

Because the home folder is shared, the host CLI (`uv run attack-range`) and Docker see the same ranges and the same user. If you have already run `attack-range init` on the host, skip step 2. Paths in API requests and CLI arguments are paths inside the container.

Copy [`docker/.env.example`](docker/.env.example) to `docker/.env` to change the ports (`ATTACK_RANGE_WEB_PORT`, `ATTACK_RANGE_API_PORT`), the home folder (`ATTACK_RANGE_HOME`), or to set `AWS_PROFILE`, `AWS_REGION`, `ARM_SUBSCRIPTION_ID`, and the Terraform state settings.

**WireGuard:** an AWS, Azure, or GCP build stops in `wait_for_vpn` and shows a WireGuard client configuration in the web console. Import it into the WireGuard app on the host, turn the tunnel on, and press continue. The containers reach the lab through the host's tunnel.

---

## Getting started without Docker

**Prerequisites**

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Terraform](https://developer.hashicorp.com/terraform/install) 1.10 or newer, installed separately (`uv sync` does not install it). `build` runs `terraform` from your `PATH`. `update` and `destroy` do the same, or use the path given with `--terraform`. Version 1.10 is the first that can lock S3 state without DynamoDB. On macOS: `brew tap hashicorp/tap && brew install hashicorp/tap/terraform`
- Credentials for your provider in the usual places: `~/.aws` or `AWS_*` for AWS, `az login` or `ARM_*` for Azure (the subscription is the one from `az account show`, unless `ARM_SUBSCRIPTION_ID` is set), Application Default Credentials (`gcloud auth application-default login`) for GCP (the project is `gcp.project` of the NetworkBinding, or `GOOGLE_CLOUD_PROJECT` and the related variables, or `gcloud config get-value project`)

**Install**

```bash
git clone <repo-url>
cd attack_range
uv sync
```

**Run**

```bash
uv run attack-range build aws/ar_aws_splunk_minimal  # register a new range from a template, create it, and print its id
uv run attack-range update add <RANGE_ID> PATH       # merge changed or new documents and apply them
uv run attack-range update change <RANGE_ID> PATH    # apply a modified file or folder already in the range
uv run attack-range update change <RANGE_ID> --set 'ar.spec.perimeter={sources: [198.51.100.4/32]}'  # change a field in place
uv run attack-range update remove <RANGE_ID> FILES   # remove config files, as shown by get, and apply
uv run attack-range share <RANGE_ID> alice --source 198.51.100.4  # give alice their own WireGuard config (--anywhere for 0.0.0.0/0)
uv run attack-range unshare <RANGE_ID> alice   # revoke alice's config and close the perimeter it opened
uv run attack-range list                      # show the ranges and their state
uv run attack-range get <RANGE_ID>            # show one range, its network, and its servers
uv run attack-range stop <RANGE_ID>           # stop a running build, update, share, or destroy
uv run attack-range destroy <RANGE_ID>        # remove a range again (asks for confirmation)
uv run attack-range init                      # set or replace the stored user name and password, and print a new API key
uv run attack-range upload azure VHD --region westeurope   # upload a .vhd or .vhd.bz2 and print its image id
uv run attack-range upload list                   # show images uploaded from this machine
uv run attack-range upload delete IMAGE           # delete an uploaded image and its resource group
```

`build` takes a template: a directory of range documents, or a single `.yaml` file that holds all documents separated by `---`. [`tmp/ar_template`](tmp/ar_template) is a Splunk server and a Windows server on AWS. Every `build` registers a new range under a fresh UUID, even from the same template, so one template can run several times. `--name` stores a name for that range. Without it, the range keeps the template network name. Cloud resources keep the network name either way. After `build`, the CLI prints the id and the private and public IP address of every server. `destroy` takes that id.

`update` takes that id and a file or directory of documents. A document with the same kind and name as one already in the range changes that document's parameters. A document that is not in the range yet is added. Documents the path does not mention stay as they are. When nothing changed, `update` does not run Terraform.

`get` takes that id and prints the range: its record, the network and servers from its documents, and the history of its states.

`upload azure` takes a `.vhd` or `.vhd.bz2` file and a region. A `.vhd` is uploaded from this machine. A `.vhd.bz2` is copied to a temporary Ubuntu VM with a 1 TB data disk, extracted there, and uploaded from that VM; the VM is then deleted. The command creates a resource group, a storage account, and a managed image, named `<resource>-<id>-<user name>` like the other cloud resources. The storage account drops the hyphens so Azure accepts it. The command prints the image id to use as `azure.imageId` and records the image in `~/.attack_range/images.yaml`. `upload list` prints that record. `upload delete` takes the image name or that id, deletes the resource group created for the upload, and removes the record. It asks for confirmation unless `--yes` is set. A `.vhd` must be a multiple of 512 bytes. `--os-type` defaults to `Linux` and `--generation` defaults to `V1`.

| Option | Command | Meaning |
|--------|---------|---------|
| `--name NAME` | `build` | Name stored for this range. Optional. Without it, the template network name is used. |
| `--set NAME.PATH=VALUE` | `build`, `update add`, `update change` | Replace a field. Repeat the option for several fields. `NAME` is the document name, or `*` for every document of this provider that has the field. `VALUE` is YAML. |
| `--local-state` | `build` | Keep the Terraform state in the range folder instead of S3, Azure Blob Storage, or Cloud Storage. `destroy` uses the same choice. |
| `--terraform BIN` | `update`, `destroy` | Terraform binary to run. Default: `terraform`. `build` always runs `terraform` from `PATH`. |
| `-y`, `--yes` | `destroy` | Skip the confirmation. Required when not running in a terminal. |
| `--force` | `destroy` | Destroy a range that is still `building` or `destroying`, and stop its terraform, ansible, and ssh processes first. |
| `--all` | `list` | Include destroyed ranges. |

---

## The home folder and range states

The first run creates `~/.attack_range` (set `ATTACK_RANGE_HOME` to use another folder) and asks for a user name and a password. Both are stored in `config.yaml` and reused after that. `attack-range init` asks again, replaces both, and creates an API key. It prints the key and stores it in `config.yaml` next to the user name and password. `$PASSWORD$` uses the new password the next time a range is loaded. The file is written so only the owner can read it. The user name is a lowercase letter followed by lowercase letters, digits, or hyphens, at most 32 characters, and it does not end with a hyphen. The password is at least 8 characters and includes a letter, a number, and a special character. A config that already has a user name asks for the password the next time attack-range runs. Outside a terminal, write `user_name` and `password` in that file before running a command. A template may use `$USER$` and `$PASSWORD$` in a document or a user-data file. Loading the range replaces them with these config values. The template files keep the tokens.

Cloud resources are named `<resource>-<first group of the range id>-<user name>`, for example `win-e6fffcb8-ada`. A range keeps the user name it was built with, so editing `config.yaml` later does not rename resources that already exist. A name that a provider cannot accept at full length keeps the id prefix and drops the user name, which is what happens to a Windows computer name.

```text
~/.attack_range/
├── config.yaml                 # user_name, password, and the API key created by `init`
├── images.yaml                 # managed images created by `upload`
├── templates/<name>/           # named range template stored by the API
├── logs/images/                # one live log per image upload or delete
└── ranges/
    └── <range id>/
        ├── range.yaml          # name, user name, provider, location, template path, state, outputs, history
        ├── documents/          # copy of the template's .yaml files and the user-data files they use
        ├── keys/               # SSH key pair; the private key stays here
        ├── wireguard/          # WireGuard client.conf for an AWS, Azure, or GCP range
        │   └── peers/          # peers.yaml and one <name>.conf per person the range is shared with
        ├── terraform/          # generated Terraform code
        └── logs/               # one live log per build, continue, update, or destroy
```

### Command logs

`build`, `continue`, `update`, and `destroy` write their output live to `ranges/<range id>/logs/<UTC time>-<command>.log`, whether they run from the CLI or the API. Image `upload` and `delete` write to `logs/images/<UTC time>-<command>-<name>.log`. The CLI prints the log path when the command starts, so `tail -f` can follow it from another terminal. Each line starts with its UTC time. The first line names the command, and the last line says how it ended, for example `=== attack-range build finished: built ===`. A log without that closing line is still running, or its process was killed. Range logs are deleted together with the range folder after a successful destroy. The web console shows these logs on the range page and the images page and follows a running log as it grows.

## API

`uv run attack-range-api` serves the same commands over HTTP. It listens on `127.0.0.1:8000`. `ATTACK_RANGE_API_HOST` and `ATTACK_RANGE_API_PORT` change that. The Elements UI is at [http://127.0.0.1:8000/openapi/elements](http://127.0.0.1:8000/openapi/elements), and the OpenAPI document is at [http://127.0.0.1:8000/openapi/openapi.json](http://127.0.0.1:8000/openapi/openapi.json).

Every request except `POST /user/login`, the OpenAPI document, and the Elements UI sends the API key in the `X-API-Key` header. The key is the `api_key` created by `attack-range init`. `POST /user/login` takes the stored user name and password and returns that key. `POST /init` replaces the user name, password, and key, and the response body contains the new key. A path in a request is a file on the machine running the API. `POST /templates` stores a range config as JSON: the same documents as the YAML files, plus any bootstrap files. The name is unique. The templates shipped in `templates/<provider>/<name>` are already available as `provider/name`, for example `aws/ar_aws_splunk_minimal`. `build` accepts that name as `template` instead of a `location`. `POST /ranges` stores the range as `building` and returns `202` while Terraform runs. `POST /ranges/{range_id}/add`, `/change`, and `/remove` store the document change, mark the range `building`, and return `202` while Terraform applies it. A change that does not alter any document returns `200` immediately. `POST /ranges/{range_id}/destroy` stores the range as `destroying` and returns `202` while Terraform removes it. When that finishes, the range folder is deleted. `GET /ranges/{range_id}` is the current state until then, and returns 404 once the range is gone. A range with a WireGuard gateway moves from `building` to `wait_for_vpn` and the response includes `wireguard_config`. Enable that configuration, then `POST /ranges/{range_id}/continue`. The state goes back to `building` and finishes as `built` or `build_failed`. Destroy and image delete do not ask again; the request is the confirmation. `POST /images` and `DELETE /images` return `202` with a `log_id` and run in the background. Every `202` response, for ranges and images, includes the `log_id` of the command log. `GET .../logs/{log_id}?offset=N` returns the text from byte `N`, the next `offset`, and whether the log is `finished`. Request it again with the returned `offset` to follow a running command.

| Method | Path | Command |
|--------|------|---------|
| `POST` | `/templates` | store a range template |
| `GET` | `/templates` | list stored templates |
| `GET` | `/templates/{name}` | show one stored template |
| `POST` | `/ranges` | `build` (returns while the range is `building`) |
| `GET` | `/ranges` | `list` |
| `GET` | `/ranges/{range_id}` | `get`, including `wireguard_config` while waiting for the VPN |
| `POST` | `/ranges/{range_id}/continue` | continue after the WireGuard tunnel is enabled |
| `POST` | `/ranges/{range_id}/add` | `update add` (returns while the range is `building`) |
| `POST` | `/ranges/{range_id}/change` | `update change` (returns while the range is `building`) |
| `POST` | `/ranges/{range_id}/remove` | `update remove` (returns while the range is `building`) |
| `POST` | `/ranges/{range_id}/share` | `share` (returns while the range is `building`). The configuration is then in `shares` of `GET /ranges/{range_id}` |
| `POST` | `/ranges/{range_id}/unshare` | `unshare` (returns while the range is `building`) |
| `POST` | `/ranges/{range_id}/stop` | `stop`. The range is `build_failed` or `destroy_failed` with the error `stopped` when the response returns |
| `POST` | `/ranges/{range_id}/destroy` | `destroy` (returns while the range is `destroying`). `force=true` also destroys a range that is still `building` or `destroying` |
| `POST` | `/user/login` | return the API key for the stored user name and password |
| `POST` | `/init` | `init` |
| `GET` | `/ranges/{range_id}/logs` | list the range's command logs, newest first |
| `GET` | `/ranges/{range_id}/logs/{log_id}` | read a range log from `offset` |
| `POST` | `/images` | `upload azure` (returns `202` while the upload runs) |
| `GET` | `/images` | `upload list` |
| `DELETE` | `/images` | `upload delete` (returns `202` while the delete runs) |
| `GET` | `/images/logs` | list image upload and delete logs, newest first |
| `GET` | `/images/logs/{log_id}` | read an image log from `offset` |

`build` copies the template into `documents/`, so later edits to the template don't change a running range. `destroy` reads the copy.

An AWS build generates a 2048-bit RSA key pair in `keys/` and imports the public key as an EC2 key pair named `key-<range id prefix>-<user name>`. Every server in the range uses that pair, including Windows. `destroy` deletes the EC2 key pair with the rest of the range. The private key stays in `keys/`.

An AWS, Azure, or GCP build also creates a WireGuard gateway on the internet subnet. The guest is the Server and ServerBinding documents in `attack_range_infrastructure/config/wireguard/`. After Terraform finishes, Ansible provisions that gateway and prints the client configuration. Copy it into the WireGuard app and enable the tunnel, then press Enter. The build then provisions the other servers over the VPN. The client configuration is also written to `wireguard/client.conf`. `update add` and `update change` keep the existing WireGuard configuration. They check that the tunnel reaches the gateway and ask you to enable the existing tunnel when it does not. Ansible then runs only for servers whose document or binding was added or changed. `update change` takes a modified file or folder, and every document in it must already be in the range. It also takes `--set`, with or without a path. Without a path, `--set` edits the documents stored for the range, so `update change <RANGE_ID> --set 'ar.spec.perimeter={sources: [198.51.100.4/32]}'` limits who can reach the lab without editing a file. The web console's range page does the same from its **Who can reach the lab** section. `update remove` takes a comma-separated list of those config files and deletes them before applying. A server binding is removed only together with its server, and a server is removed only together with its binding. `get` prints the public endpoint and the path of the file.

### Sharing a range

`share <RANGE_ID> NAME --source IP` lets someone else into a built AWS, Azure, or GCP range. `IP` is the public address or prefix they connect from. `--anywhere`, or `--source 0.0.0.0`, means `0.0.0.0/0`. When the perimeter does not admit that address yet, it is added, the same way as a perimeter change with `update change --set`, and Terraform applies it. When it already does, for example because the perimeter is `0.0.0.0/0` or holds a prefix that contains the address, only the gateway changes. Ansible then adds a WireGuard peer for `NAME` on the gateway, with its own key pair and tunnel address, and writes the client configuration to `wireguard/peers/NAME.conf`. Send that file over a private channel, because it holds their private key. The gateway restarts WireGuard, so tunnels that are already connected drop for a moment. `get` lists every share, and the web console's range page has a **Shared access** card with the same actions.

`unshare <RANGE_ID> NAME` removes the peer and deletes its keys on the gateway, so the configuration that was handed out stops working, even if the same name is shared again later. When the share added its source to the perimeter and no other share uses it, the source is removed again. `--keep-source` leaves the perimeter as it is. A share or unshare whose gateway step fails leaves the range `build_failed`. The next share or unshare that succeeds brings it back to `built`.

Each range moves through these states, and `range.yaml` records every change with its time and error:

```mermaid
stateDiagram-v2
    [*] --> created: build
    created --> building
    created --> build_failed: template copy failed
    building --> wait_for_vpn
    building --> built
    building --> build_failed
    building --> build_failed: stop
    building --> destroying: destroy --force
    wait_for_vpn --> building
    wait_for_vpn --> build_failed: stop
    wait_for_vpn --> destroying: destroy
    built --> building
    built --> destroying: destroy
    build_failed --> building
    build_failed --> destroying: destroy
    destroying --> destroying: destroy --force
    destroying --> destroyed
    destroying --> destroy_failed
    destroying --> destroy_failed: stop
    destroy_failed --> destroying: destroy
    destroyed --> [*]
```

A failed or interrupted build ends in `build_failed` and can still be destroyed. A failed destroy can be run again. After a successful destroy, the range folder is deleted, including its record, documents, keys, and WireGuard client configuration. A destroyed range that is still on disk is deleted by the next command (`build`, `destroy`, or `list`), which says so on stderr. Ranges in any other state are never deleted. The same command marks a range `build_failed` when it has been `building` for longer than 120 minutes, measured from the time it entered `building`. A range in `wait_for_vpn` can be destroyed. A range that is still `building` cannot, unless `destroy` is run with `--force` (or the API is called with `force=true`). That stops the range's terraform, ansible, and ssh processes and then destroys the infrastructure. A range stuck in `destroying`, for example because the process running the destroy was killed or the API container restarted, is destroyed again with `destroy --force` in the same way.

`stop <RANGE_ID>` ends whatever runs for a range without destroying anything: a `build`, `update`, or `share` that is `building` or `wait_for_vpn` becomes `build_failed`, and a `destroy` that is `destroying` becomes `destroy_failed`, each with the error `stopped`. It works whether the command runs in another terminal or in the API, and the web console's range page has a **Stop** button for it. The range is stored as failed first. Then every running log of the range gets an empty `<log>.stop` file next to it, and the range's terraform, ansible, and ssh processes are stopped. The command that writes a marked log starts no further terraform or ansible process, so a killed play is not retried and servers that follow it in `after` do not start. What was created so far stays in place. Run `update change <RANGE_ID>` with the template to provision it again, or `destroy` it. `destroy --force` marks the running logs in the same way before it stops the processes.

---

## Describing a range

A template holds four kinds of documents (API version `v0.1`), either in the `*.yaml` and `*.yml` files of a directory or in one file:

| Kind | Describes |
|------|-----------|
| `Network` | Address space, zones (`internet`, `private`, `isolated`), segments, internet and NAT gateways, reachability, the perimeter, and filters (allow-lists of flows). Provider neutral. |
| `NetworkBinding` | How one provider realizes the network, for example a VPC with subnets and security groups on AWS. |
| `Server` | One guest: login, interfaces with their segment and address, optional bootstrap file, provisioning steps, and the services the web console links to. Provider neutral. |
| `ServerBinding` | How one provider realizes the server, for example instance type, AMI, and root volume on AWS. |

When `bootstrap.userData` is omitted, a server uses `attack_range_infrastructure/config/user_data/<server>.<provider>.*` when that file exists. A set name is read from `user-data/` in the template directory, except a name such as `win.ps1`, which uses `config/user_data/win.<provider>.ps1`. One directory can hold bindings for several providers next to each other. Each command uses the bindings of one provider.

Example network ([`tmp/ar_template/ar.network.yaml`](tmp/ar_template/ar.network.yaml), shortened):

```yaml
apiVersion: v0.1
kind: Network
metadata:
  name: ar
spec:
  addressSpace:
    cidr: 10.0.0.0/16
  zones:
    - name: edge
      exposure: internet
    - name: private
      exposure: private
  segments:
    - name: public
      zone: edge
      cidr: 10.0.1.0/24
    - name: mgmt
      zone: private
      cidr: 10.0.2.0/24
  gateways:
    - name: internet
      type: internet
      attach: public
    - name: egress
      type: nat
      attach: public
      serves: [mgmt]
  reachability:
    - from: mgmt
      to: internet
      via: egress
```

**Tags.** A NetworkBinding can set tags for every resource of the range, for example to meet a tagging policy of the account:

```yaml
kind: NetworkBinding
spec:
  network: ar
  provider: aws
  location: eu-central-1        # becomes the provider region
  tags:
    splunkit_environment_type: non-prd
    splunkit_data_classification: private
```

| Provider | How the tags are applied |
|----------|--------------------------|
| AWS | `default_tags` of the `aws` provider, so every taggable resource gets them |
| Azure | Merged into the `tags` of every taggable resource (resource group, virtual network, public IPs, NAT gateways, NSGs, NICs, VMs) |
| GCP | `default_labels` of the `google` provider. Keys and values are lowercased, other characters become `_`, and every resource also gets the `attack-range` label |

Keys are 1 to 128 characters and values at most 256. Keys must not start with `aws:`, `azure`, or `goog`, must not contain `< > % & \ ? /`, and must not be `Name` or `attack-range`, which Attack Range sets itself.

The documents are validated before anything runs: every reference must exist, addresses must lie inside their segment, every server needs a binding for the chosen provider, and all bindings must use the same location.

## AI-assisted template development

An AI coding agent can write a template for you. Describe the lab, or point the agent at a threat report, and it writes the documents, reuses bundled roles or finds roles on Ansible Galaxy, writes new roles when nothing fits, and validates the template offline. Start [Claude Code](https://claude.com/claude-code) in the checkout and ask, for example:

```text
Build a new cyber range in AWS for the following report that it contains the same
infrastructure and software mentioned in this report: <report URL>
```

The repository ships what the agent needs:

- [`CLAUDE.md`](CLAUDE.md): the workflow, the configuration language, and the rules for templates and roles
- an Ansible Galaxy MCP server in [`mcp-servers/galaxy`](mcp-servers/galaxy/README.md), registered in [`.mcp.json`](.mcp.json)
- Ansible skills to write and review roles, pinned in [`skills-lock.json`](skills-lock.json). Install them once with `npx skills install -a claude-code`, as described in [Install the skills](docs/ai-assisted-templates.md#install-the-skills).

Review the result before you build: push new roles to the branch the template clones from, check what faces the internet, and read the agent's list of what it couldn't verify. [`aws/ar_aws_dfir_lab_crushftp_inc`](templates/aws/ar_aws_dfir_lab_crushftp_inc) was built this way from a DFIR Report case. See [docs/ai-assisted-templates.md](docs/ai-assisted-templates.md).

---

## Terraform state

| Provider | State is stored in |
|----------|--------------------|
| AWS | S3 bucket `attack-range-tfstate-<account id>-<region>`: versioned, encrypted, public access blocked, locked with S3 lock files |
| Azure | Storage account `artfstate<hash>` in resource group `attack-range-tfstate`, container `tfstate`, locked with blob leases |
| GCP | Cloud Storage bucket `attack-range-tfstate-<hash of project and region>`: versioned, public access prevention enforced, locked by GCS; key `<prefix>/<range id>/default.tfstate` |

The bucket or storage account is shared by all ranges in an account (subscription, project) and region. It is created on first use and is never deleted, including by `destroy`. Each range gets its own key, `<prefix>/<range id>/terraform.tfstate`, so ranges built from the same template never share state. Existing local state is copied into the remote store on the next run.

| Variable | Overrides |
|----------|-----------|
| `ATTACK_RANGE_STATE_PREFIX` | Key prefix (default `attack-range`) |
| `ATTACK_RANGE_STATE_BUCKET` | S3 bucket name (AWS) or Cloud Storage bucket name (GCP) |
| `ATTACK_RANGE_STATE_RESOURCE_GROUP` | Azure resource group |
| `ATTACK_RANGE_STATE_STORAGE_ACCOUNT` | Azure storage account |

---

## Code layout

The code follows a clean architecture. Use cases depend only on abstract ports, and the CLI wires the concrete implementations together with [dependency-injector](https://python-dependency-injector.ets-labs.org/).

| Package | Contents |
|---------|----------|
| [`attack_range/domain`](attack_range/domain) | Pydantic models of the four document kinds, `RangeRecord`, and the `RangeState` state machine |
| [`attack_range/application`](attack_range/application) | `CyberRange` and its consistency checks, and the ports `CyberRangeRepository`, `RangeStore`, `RangeDocuments`, `Provisioner`, and `ProvisionLog` |
| [`attack_range/use_cases`](attack_range/use_cases) | `Build`, `Destroy`, `ListRanges`, and `PruneRanges`, with their input and output DTOs and output boundaries |
| [`attack_range_infrastructure`](attack_range_infrastructure) | The home folder, `FileCyberRangeRepository` (reads templates), `YamlRangeStore` and `FileRangeDocuments` (keep ranges in the home folder), and `TerraformProvisioner` with one renderer per provider and the state backends |
| [`cli`](cli) | Argument parsing, the dependency-injection container, and the console presenters |
| [`tests`](tests) | Unit tests, plus `terraform validate` of the generated code |

A new provisioner, for example one that generates Bicep, implements `Provisioner` (`render`, `plan`, `apply`, `destroy`, `clean`) and is registered in [`cli/container.py`](cli/container.py). The same goes for keeping range records in a database instead of YAML files: implement `RangeStore` (`create`, `get`, `update`, `list`, `delete`), and `RangeDocuments` if the documents should move too, and swap them in the container.

**Run the tests**

```bash
uv run pytest
```

The tests use a temporary home folder and never touch `~/.attack_range`. The `terraform validate` tests download the Terraform providers and are skipped when Terraform is not installed.

---

## Support
Please use the [GitHub issue tracker](https://github.com/splunk/attack_range/issues) to submit bugs or request features.

If you have questions or need support, you can:

* Join the [#security-research](https://splunk-usergroups.slack.com/archives/C1S5BEF38) room in the [Splunk Slack channel](http://splunk-usergroups.slack.com)
* Post a question to [Splunk Answers](http://answers.splunk.com)
* If you are a Splunk Enterprise customer with a valid support entitlement contract and have a Splunk-related question, you can also open a support case on the https://www.splunk.com/ support portal

---

## Contributing
We welcome feedback and contributions from the community! Please see our [contribution guidelines](docs/CONTRIBUTING.md) for more information on how to get involved.

---

## Author
* [Jose Hernandez](https://twitter.com/_josehelps)
* [Patrick Bareiß](https://twitter.com/bareiss_patrick)

## Contributors
* [Bhavin Patel](https://twitter.com/hackpsy)
* [Rod Soto](https://twitter.com/rodsoto)
* Russ Nolen
* Phil Royer
* [Joseph Zadeh](https://twitter.com/JosephZadeh)
* Rico Valdez
* [Dimitris Lambrou](https://twitter.com/etz69)
* [Dave Herrald](https://twitter.com/daveherrald)
* Ignacio Bermudez Corrales
* Peter Gael
* Josef Kuepker
* Shannon Davis
* [Mauricio Velazco](https://twitter.com/mvelazco)
* [Teoderick Contreras](https://twitter.com/tccontre18)
* [Lou Stella](https://twitter.com/ljstella)
* [Christian Cloutier](https://github.com/ccl0utier)
* Eric McGinnis
* [Micheal Haag](https://twitter.com/M_haggis)
* Gowthamaraj Rajendran
* [Christopher Caldwell](https://github.com/cudgel)
* [Zachary Christensen](https://github.com/ZachTheSplunker)
* [JerinSaji0](https://github.com/JerinSaji0)
* [Michal Cichorz](https://github.com/cichyx96)
