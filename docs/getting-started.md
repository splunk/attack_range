[Docs](README.md)

# Getting started

This page takes you from a fresh clone to a running range. Docker is the quickest way: its images already contain Terraform, Ansible with WinRM support, the Azure CLI, and SSH.

## What you need

| | AWS | Azure | GCP | VMware |
|---|---|---|---|---|
| Cloud credentials | `aws configure` or `aws sso login` (`~/.aws`), or `AWS_*` variables | `az login` (`~/.azure`), or `ARM_*` variables | Application Default Credentials: `gcloud auth application-default login`, or `GOOGLE_APPLICATION_CREDENTIALS` | `VSPHERE_SERVER`, `VSPHERE_USER`, `VSPHERE_PASSWORD` |
| [WireGuard](https://www.wireguard.com/install/) app on your machine | yes | yes | yes | no |

On Azure, Attack Range uses the subscription that `az account show` reports, unless `ARM_SUBSCRIPTION_ID` is set.

On GCP, the project is `gcp.project` of the NetworkBinding when set. Otherwise it comes from `GOOGLE_PROJECT`, `GOOGLE_CLOUD_PROJECT`, `GCLOUD_PROJECT`, `CLOUDSDK_CORE_PROJECT`, or `gcloud config get-value project`. The project needs the Compute Engine and Cloud Storage APIs enabled. Linux servers are reached with SSH keys in instance metadata, so an organization policy that enforces OS Login (`compute.requireOsLogin`) breaks provisioning.

> [!NOTE]
> The Docker images don't contain the gcloud CLI, and `docker-compose.yml` doesn't mount gcloud credentials. Build GCP ranges with the CLI on your machine ([Option 2](#option-2-without-docker)).

Some bundled templates use AWS Marketplace images. Subscribe to **Kali Linux** in the AWS Marketplace once before you build a template that contains a Kali server.

## Option 1: Docker (recommended)

You need [Docker](https://docs.docker.com/get-docker/) with Docker Compose v2.

**1. Build the images**

```bash
git clone https://github.com/splunk/attack_range.git
cd attack_range/docker
docker compose build
```

**2. Create your user name and password (first time only)**

```bash
docker compose run --rm cli init
```

`init` asks for a user name and a password, stores them in `~/.attack_range/config.yaml` on your machine, and prints an API key.

- The user name starts with a lowercase letter and has at most 32 lowercase letters, digits, or hyphens. It does not end with a hyphen.
- The password has at least 8 characters, including a letter, a number, and a special character.

> [!IMPORTANT]
> Servers in your ranges use the same user name and password: templates write them as `$USER$` and `$PASSWORD$`. Pick a password you are fine using on lab machines.

The user name is also part of every cloud resource name, for example `win-e6fffcb8-ada`, so people who share one cloud account can tell their resources apart.

**3. Start the API and the web console**

```bash
docker compose up -d
```

| URL | What |
|---|---|
| <http://localhost:8080> | Web console. Log in with the user name and password from step 2. |
| <http://localhost:8000/openapi/elements> | API documentation. Send the API key in the `X-API-Key` header. |

**4. Build your first range**

In the web console, open **Templates**, pick `aws/ar_aws_splunk_windows` (or `azure/ar_azure_splunk_windows`, `gcp/ar_gcp_splunk_windows`), and choose **Build a range from this**. See [Your first range](#your-first-range) for what happens next.

### Everyday Docker commands

```bash
docker compose up -d                  # start the API and the web console
docker compose logs -f api            # follow the API output
docker compose down                   # stop both
docker compose build                  # rebuild after pulling new code

# The CLI, with the same image and folders as the API
docker compose run --rm cli list
docker compose run --rm cli build templates/aws/ar_aws_splunk_minimal
docker compose run --rm cli get <RANGE_ID>
docker compose run --rm cli destroy <RANGE_ID>
```

Templates are mounted into the containers, so you don't need to rebuild after editing a template.

### Folders shared with your machine

| Your machine | Container | Purpose |
|---|---|---|
| `~/.attack_range` | `/root/.attack_range` | Home folder: `config.yaml`, ranges, images, saved templates, logs |
| `~/.aws`, `~/.azure` | `/root/.aws`, `/root/.azure` | Cloud credentials |
| `templates/` | `/app/templates` (read-only) | Bundled templates |
| `custom_images/` | `/app/custom_images` (read-only) | Disk images for `upload azure`, for example `/app/custom_images/fmc.vhd.bz2` |

The CLI on your machine (`uv run attack-range`) and the containers share the home folder, so they see the same ranges and the same user. If you already ran `attack-range init` on your machine, skip step 2.

Paths in CLI arguments and API requests are paths **inside the container**.

### Docker settings

Copy [`docker/.env.example`](../docker/.env.example) to `docker/.env` to change these settings. All of them are optional.

| Variable | Default | Meaning |
|---|---|---|
| `ATTACK_RANGE_WEB_PORT` | `8080` | Port of the web console |
| `ATTACK_RANGE_API_PORT` | `8000` | Port of the API |
| `ATTACK_RANGE_HOME` | `~/.attack_range` | Home folder on your machine |
| `AWS_PROFILE`, `AWS_REGION` | | AWS profile and region |
| `ARM_SUBSCRIPTION_ID` | | Azure subscription |
| `ATTACK_RANGE_STATE_*` | | Terraform state location, see [Terraform](terraform.md) |
| `ATTACK_RANGE_CORS_ORIGINS` | | Extra browser origins allowed to call the API directly, comma-separated |

## Option 2: Without Docker

You need:

- [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs Python 3.13 and the Python dependencies, including Ansible
- [Terraform](https://developer.hashicorp.com/terraform/install) 1.10 or newer on your `PATH`. `uv sync` does not install it. 1.10 is the first version that locks S3 state without DynamoDB. On macOS: `brew tap hashicorp/tap && brew install hashicorp/tap/terraform`
- For GCP, the [gcloud CLI](https://cloud.google.com/sdk/docs/install) to create Application Default Credentials
- `ssh` and `git`. On macOS, also GNU tar (`brew install gnu-tar`) for templates that deploy Splunk apps.

```bash
git clone https://github.com/splunk/attack_range.git
cd attack_range
uv sync
uv run attack-range init                                   # user name, password, API key
uv run attack-range build templates/aws/ar_aws_splunk_windows
```

To run the API and web console without Docker:

```bash
uv run attack-range-api                       # API on 127.0.0.1:8000
cd web && npm install && npm run dev          # web console on http://localhost:5173
```

The development server forwards `/api` to the API.

`ATTACK_RANGE_API_HOST` and `ATTACK_RANGE_API_PORT` change where the API listens.

## Your first range

Whichever way you start a build, it runs through the same steps:

1. **Terraform** creates the network, the servers, and a WireGuard gateway. The state is `building`.
2. Ansible configures the gateway. The range moves to **`wait_for_vpn`** and shows a WireGuard client configuration.
3. **You connect the VPN**: import the configuration into the WireGuard app and turn the tunnel on. Then press **Continue** in the web console, or Enter in the CLI.
4. **Ansible** configures the servers over the tunnel, with the roles each server lists. Servers that don't depend on each other are configured at the same time.
5. The range is **`built`**. The range page lists each server's services, such as Splunk Web on `http://10.0.2.10:8000`, with the login.

You can follow a build live in the web console, or with `tail -f` on the log file the CLI prints.

When you are done, destroy the range so it stops costing money:

```bash
uv run attack-range destroy <RANGE_ID>
```

## Next steps

- [Concepts](concepts.md) explains templates, ranges, and range states.
- [Templates](templates.md) lists the bundled templates and shows how to write your own.
- [Networking and the VPN](networking.md) explains the WireGuard gateway and the perimeter.
