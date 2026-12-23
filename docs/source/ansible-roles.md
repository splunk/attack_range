# Ansible Roles

Attack Range uses **Ansible** to configure every server in your range: the VPN router and all lab hosts (Splunk, Windows, Linux, Kali, etc.). Which software and behavior each host gets is defined by **roles**. You choose those roles in a **template** (and thus in the generated config). Crucially, **you can use any Ansible Galaxy role** in a template to define a new configuration—not only the ones shipped with Attack Range.

## Using any Ansible Galaxy role in a template

Templates define the layout of your range. Under `attack_range`, each server has a **roles** list. Every role you list there is:

1. **Installed automatically** — Before any playbook runs, Attack Range extracts all role names from the config and runs `ansible-galaxy install <role_name>` for each. So any role that exists on [Ansible Galaxy](https://galaxy.ansible.com/) can be used.
2. **Applied at build time** — The main lab playbook is generated from your config. Each server gets a play that runs exactly the roles you attached to it, in order, with any variables you passed.

So if you want to add a custom stack (e.g. a different Splunk app, a monitoring role, or a security tool), add the Galaxy role name to the **roles** list of the right server in your template and build from that template. No need to modify Attack Range code.

### Role name format

Use the **Galaxy role name** as it appears on Ansible Galaxy. That is usually `namespace.role_name` (e.g. `geerlingguy.nginx`, `P4T12ICK.ludus_ar_splunk`). The same format is used when you run `ansible-galaxy install namespace.role_name`.

### Declaring roles in a template

In the template (and thus in the config), each server is a list entry under `attack_range`. The **roles** key is a list. You can use either of these forms:

**Role name only (string):**

```yaml
attack_range:
  - name: myserver
    instance_type: t3.medium
    ip_last_octet: 20
    linux: true
    user_name: ubuntu
    roles:
      - geerlingguy.docker
      - some_namespace.some_role
```

**Role with variables (dictionary):**

```yaml
attack_range:
  - name: splunk
    ...
    roles:
      - role: P4T12ICK.ludus_ar_splunk
        vars:
          ludus_ar_splunk_password: "MySecurePass"
      - role: geerlingguy.nginx
        vars:
          nginx_http_port: 8080
```

- **role** — The Galaxy role name (required in the dict form).
- **vars** — Optional variables passed to that role for this host. Follow the role’s documentation on variable names and values.
- **inventory_name** — Optional. If set, this role is applied to the host group with that name instead of the server’s `name`. Used when one role expects a specific group name in the inventory.

You can mix string and dict entries in the same **roles** list. Multiple roles on the same server run in the order listed.

### Example: defining a new configuration with Galaxy roles

1. Copy an existing template from `templates/<provider>/` (e.g. `splunk_minimal_aws.yml`).
2. Add or replace roles under the server(s) you want to change. Use any Galaxy role names.
3. For each role that needs options, use the dict form and set **vars** according to the role’s docs.
4. Save the template (e.g. as `templates/aws/my_custom_range.yml`) and build from it via the app or API (e.g. template `aws/my_custom_range`).

At build time, Attack Range will install every listed Galaxy role and run them on the matching hosts. No extra steps are required.

## How roles are installed and run

- **Source of truth:** The config file (created from your template) in `config/<attack_range_id>.yml`. Its `attack_range` section lists servers and their **roles**.
- **Installation:** Before the VPN and lab playbooks run, the controller scans `attack_range` for all role names (from both `role: name` and plain `name` in the list) and runs `ansible-galaxy install` for each. So only roles referenced in your config are installed.
- **Execution:** The lab playbook (`lab.yaml`) is generated from the same config: one play per host (or per `inventory_name` group), with that host’s roles and vars. So the exact roles and variables you put in the template are what run on each machine.

This is why **any** Galaxy role can define your configuration: if it’s in the template’s **roles** list, it gets installed and executed.

## Local development with a role checkout

When developing or testing an Ansible role locally, you can point Attack Range at a directory on disk instead of downloading from Ansible Galaxy. Templates still use the normal Galaxy role name (e.g. `P4T12ICK.ludus_ar_splunk`); only the install source changes.

### `ATTACK_RANGE_LOCAL_ROLES`

Set this environment variable to a JSON object mapping Galaxy role names to **local filesystem paths** (paths must exist where Attack Range runs):

```bash
export ATTACK_RANGE_LOCAL_ROLES='{"P4T12ICK.ludus_ar_splunk": "/local_roles/ludus_ar_splunk"}'
```

Keys must match the role name in your template exactly. During build, overridden roles are installed with `ansible-galaxy install <path>,<role_name>` instead of downloading from Galaxy. Each build uses `--force`, so edits to your mounted checkout are picked up on the next run.

### Docker Compose workflow

1. Clone your role repo on the host (e.g. `~/projects/ludus_ar_splunk`).
2. Mount it into the CLI or API container and set `ATTACK_RANGE_LOCAL_ROLES`. Example volume in `docker/docker-compose.yml` or a `docker-compose.override.yml`:

   ```yaml
   volumes:
     - ~/projects/ludus_ar_splunk:/local_roles/ludus_ar_splunk:ro
   environment:
     - ATTACK_RANGE_LOCAL_ROLES={"P4T12ICK.ludus_ar_splunk": "/local_roles/ludus_ar_splunk"}
   ```

   Paths in `ATTACK_RANGE_LOCAL_ROLES` are **container paths** (`/local_roles/...`), not host paths. See `docker/.env.example` for a template.

3. Build as usual:

   ```bash
   docker compose --profile cli -f docker/docker-compose.yml run --rm attack_range build -t aws/splunk_minimal_aws
   ```

Roles not listed in `ATTACK_RANGE_LOCAL_ROLES` continue to install from Ansible Galaxy.

### Using the patched Windows role forks

Three Windows roles have GCP fixes in forks that are not yet published to Ansible Galaxy:

| Role in templates | Fork and branch | Fixes |
|---|---|---|
| `P4T12ICK.ludus_ar_windows` | `stacypurcell-collab/ludus_ar_windows`, `gcp-post-reboot-delay` | Wait for WinRM on first boot and after reboots; retry the Defender uninstall |
| `P4T12ICK.ar_domain_controller` | `stacypurcell-collab/ar_domain_controller`, `gcp-dc-reboot-wait` | Wait for WinRM after the DC promotion reboot; retry DC membership |
| `P4T12ICK.ar_domain_join` | `stacypurcell-collab/ar_domain_join`, `gcp-join-reboot-wait` | Wait for WinRM after reboots; join with a unique hostname (GCP NetBIOS collision) |

To use them with Docker Compose:

1. Clone the forks beside this repository, so the folder holds `attack_range/` and the three role folders side by side:

   ```bash
   cd ..   # the folder that contains attack_range/
   git clone -b gcp-post-reboot-delay https://github.com/stacypurcell-collab/ludus_ar_windows.git
   git clone -b gcp-dc-reboot-wait    https://github.com/stacypurcell-collab/ar_domain_controller.git
   git clone -b gcp-join-reboot-wait  https://github.com/stacypurcell-collab/ar_domain_join.git
   ```

2. Copy the example override, which mounts the forks into the containers:

   ```bash
   cd attack_range/docker
   cp docker-compose.override.example.yml docker-compose.override.yml
   ```

3. Copy `.env.example` to `.env` and uncomment the `ATTACK_RANGE_LOCAL_ROLES` line for these roles.
4. Start (or rebuild) the stack from the `docker/` folder: `docker compose up -d --build`.

`docker-compose.override.yml` and `.env` are ignored by git, so local changes to them are never committed. Once the fixes are merged upstream and published to Galaxy, remove the override and the `.env` line to go back to the Galaxy releases.

## Cisco FMC Galaxy role

The `P4T12ICK.ar_cisco_fmc` role waits for the FMC REST API and for FTDv to finish booting, starts a 90-day Smart License evaluation (required before FMCv will accept FTD), creates a lab access policy, then registers FTDv and waits until the device appears in FMC. FMC accepting registration (`202`) is not enough — first boot plus sftunnel join often takes another 10–30 minutes. Seeing FTD under **Devices** is registration success, not a successful policy deploy. The REST add-device API defaults the performance tier to **FTDv50** (12 vCPU / 24 GB); this lab uses `c5.xlarge` (4 vCPU / 8 GB), so the role registers **FTDv5**, names Ethernet0/0 `outside` (`10.0.4.x`) and Ethernet0/1 `inside` (`10.0.5.x`), and submits the first deploy. Use it from the `aws/cisco_fmc_ftd_aws` template. The AWS account must already be subscribed to the Cisco FMCv and FTDv Marketplace listings. **FMC/FTD logging to Splunk is not automated** — configure Audit Log and Integrations > Splunk in the FMC GUI after the build (see [Templates](templates.md#cisco_fmc_ftd_aws)).

## Splunk syslog inputs

The `aws/cisco_fmc_ftd_aws` template builds **Splunk first**, then FMC/FTD, then Windows on the FTD inside network:

1. `P4T12ICK.ludus_ar_splunk` — install Splunk Enterprise on `10.0.2.10` with **Cisco Security Cloud** in `ludus_ar_splunk_apps`, and with `ludus_ar_splunk_syslog: true` create index `syslog` plus UDP/TCP inputs on **514** (FMC audit, `cisco:fmc:audit`) and **1514** (FTD events, `cisco:ftd:syslog`).
2. `P4T12ICK.ar_cisco_fmc` — register FTD, name inside/outside interfaces, attach security zones, add an allow-and-log rule with lab IPS policy **AR-IPS-Policy** (Balanced base, Snort 3 SID `1:498` **INDICATOR-COMPROMISE id check returned root** enabled so `http://testmyids.com/` alerts), PAT `10.0.5.0/24` to the outside interface, and route VPN/mgmt/default via outside. Configure FMC Audit Log (`10.0.2.10:514`) and Integrations > Splunk (`10.0.2.10:1514`) in the GUI after the build.
3. `P4T12ICK.ludus_ar_windows` — Windows Server 2022 at `10.0.5.11` (`network: inside`). Traffic to Splunk and the internet is steered through FTDv (inside PAT to the outside interface).

Search in Splunk:

- Audit logs: `index=syslog sourcetype=cisco:fmc:audit`
- Firewall events: `index=syslog sourcetype=cisco:ftd:syslog`

## PentestGPT agent with Secret Manager

The `kali_pentestgpt` role (used by `gcp/splunk_windows_kali_pentestgpt_gcp`) installs the
[PentestGPT](https://github.com/GreyDGL/PentestGPT) autonomous agent on the Kali host. The agent
drives the Claude Code CLI with an Anthropic API key held in **GCP Secret Manager**. The key is
pulled at run time via the VM's service account, so it never lands in the repo, the range config,
the build log, or the Kali disk.

### One-time setup (per GCP project)

Run these once. They need the Secret Manager Admin and Service Account Admin roles (or Owner),
and permission to set IAM policy. Put the API key in a file first so it never enters your shell
history:

```bash
PROJECT=your-project-id
SA=kali-agent

# 1. Enable the Secret Manager API
gcloud services enable secretmanager.googleapis.com --project "$PROJECT"

# 2. Create the secret from a key file, then remove the file
printf '%s' 'sk-ant-...' > /tmp/anthropic-key   # or write it with an editor
gcloud secrets create anthropic-api-key --project "$PROJECT"   --replication-policy=automatic --data-file=/tmp/anthropic-key
shred -u /tmp/anthropic-key                      # rm on macOS

# 3. Create the service account for the Kali host
gcloud iam service-accounts create "$SA" --project "$PROJECT"   --display-name "Attack Range Kali agent"

# 4. Let that service account read the secret
gcloud secrets add-iam-policy-binding anthropic-api-key --project "$PROJECT"   --member="serviceAccount:${SA}@${PROJECT}.iam.gserviceaccount.com"   --role=roles/secretmanager.secretAccessor

# 5. Let your deploy identity attach the service account to instances. This is the identity
#    Terraform runs as: your user, or the service account your ADC impersonates
#    (gcloud auth application-default login --impersonate-service-account=DEPLOY_SA).
gcloud iam service-accounts add-iam-policy-binding   "${SA}@${PROJECT}.iam.gserviceaccount.com" --project "$PROJECT"   --member="serviceAccount:DEPLOY_SA" --role=roles/iam.serviceAccountUser
```

Then set the service account email on the Kali host in the template:

```yaml
- name: kali
  service_account_email: kali-agent@your-project-id.iam.gserviceaccount.com
```

To rotate the key later, add a new version and the launcher picks it up on the next run (it reads
the `latest` version):

```bash
printf '%s' 'sk-ant-NEW' > /tmp/anthropic-key
gcloud secrets versions add anthropic-api-key --project "$PROJECT" --data-file=/tmp/anthropic-key
shred -u /tmp/anthropic-key
```

### Running the agent

SSH to the Kali host and run the launcher against a lab target:

```bash
pentestgpt-run 10.0.2.11 "Assess the Windows host for exploitable vulnerabilities."
```

The agent runs real tools against the target and spends Anthropic API credits, so use a dedicated
key with a spend limit set in the Anthropic console, and point it only at hosts in the range.

## ACE with Secret Manager

The `ace_server` role (used by `gcp/splunk_windows_kali_ace_gcp`) runs ACE (Adversary Chain
Engine) with Docker Compose on its own Ubuntu host (`ace`, 10.0.2.13). ACE's source is in a
private repository and is not part of Attack Range. By default the role copies it from an ACE
checkout on your machine: the SAR docker compose mounts `../../ACE` (an ACE clone beside
`attack_range`, or `ACE_SRC_DIR` in `docker/.env`) read-only at `/ace-src`, and the role copies
the committed tree at `ace_server_local_ref` to the host with `git archive`. No GitHub credentials
reach the range. Alternatively, the host can clone the repo itself with a read-only deploy key
(see below). The Anthropic key is pulled from Secret Manager by `/usr/local/sbin/ace-up` each time ACE starts and
is never written to the repo, the range config, the build log, or ACE's `.env`.

### One-time setup

Clone ACE beside `attack_range` with your own GitHub access, then rebuild the SAR containers so
the mount takes effect:

```bash
cd ~/SAR && gh repo clone OWNER/ACE-REPO ACE
cd ~/SAR/attack_range/docker && docker compose up -d --build
```

Per GCP project, do the PentestGPT setup above first (Secret Manager API, the service account and
`iam.serviceAccountUser`); the ACE host reuses that service account. ACE uses its own Anthropic
key, separate from the PentestGPT key, so store it as `ace-anthropic-api-key`:

```bash
printf '%s' 'sk-ant-...' > /tmp/ace-key
gcloud secrets create ace-anthropic-api-key --project "$PROJECT"   --replication-policy=automatic --data-file=/tmp/ace-key
shred -u /tmp/ace-key                            # rm on macOS
gcloud secrets add-iam-policy-binding ace-anthropic-api-key --project "$PROJECT"   --member="serviceAccount:${SA}@${PROJECT}.iam.gserviceaccount.com"   --role=roles/secretmanager.secretAccessor
```

#### Optional: clone on the host with a deploy key

Only needed if you leave `ace_server_local_src` empty. Adding a deploy key needs admin on the
ACE repo.

```bash
PROJECT=your-project-id
SA=kali-agent
REPO=OWNER/ACE-REPO

# 1. Make a key pair with no passphrase, in a private temp dir
KEYDIR=$(mktemp -d)
ssh-keygen -t ed25519 -N '' -C attack-range-ace -f "$KEYDIR/id"

# 2. Add the public half to the ACE repo as a read-only deploy key (needs admin on the repo;
#    otherwise send id.pub to a repo admin to add under Settings > Deploy keys, write access off)
gh repo deploy-key add "$KEYDIR/id.pub" --repo "$REPO" --title attack-range-ace

# 3. Store the private half in Secret Manager, then delete the key files
gcloud secrets create ace-deploy-key --project "$PROJECT"   --replication-policy=automatic --data-file="$KEYDIR/id"
rm -rf "$KEYDIR"

# 4. Let the service account read it
gcloud secrets add-iam-policy-binding ace-deploy-key --project "$PROJECT"   --member="serviceAccount:${SA}@${PROJECT}.iam.gserviceaccount.com"   --role=roles/secretmanager.secretAccessor
```

Then set `ace_server_local_src: ""` and `ace_server_repo` (`git@github.com:OWNER/ACE-REPO.git`)
on the `ace` host in the template.

To use Cloudflare R2 for ACE's artefacts instead of the host's disk, store the R2 access key id
and secret as `ace-r2-access-key-id` and `ace-r2-secret-access-key` (same commands and binding as
above) and set `ace_server_s3_bucket` and `ace_server_s3_endpoint_url`.

### Using ACE

Over the range VPN, open `http://10.0.2.13:5173` and log in with `ace_server_admin_email` /
`ace_server_admin_password` from the template. To deploy newer ACE code, commit or pull it in
your local checkout and rerun the range's provisioning. On the host, restart ACE with
`sudo systemctl restart ace` (this also picks up a rotated Anthropic key). Don't run a bare
`docker compose up` in `/opt/ace`: it would recreate the backend without its key.

## ARTEX with Secret Manager

The `artex_server` role (used by `gcp/splunk_windows_kali_artex_gcp`) runs ARTEX, a self-hosted
LLM-driven autonomous pentest platform, in Docker Compose on its own `artex` host (10.0.2.13).
ARTEX is open source, so the VM clones the public repo and builds its images locally; nothing from
it is shipped in the fork. It reuses the same offensive-tools Anthropic key as PentestGPT
(`anthropic-api-key` in Secret Manager) -- follow the one-time
[PentestGPT setup](#pentestgpt-agent-with-secret-manager) to create the secret and the service
account, then attach that service account to the `artex` host (already wired in the template).

The Anthropic key is never written to disk: `/usr/local/sbin/artex-up` fetches it from Secret
Manager at start time and exports it into the `docker compose` environment only. `POSTGRES_PASSWORD`,
`ARTEX_RUNNER_TOKEN` and `ARTEX_SECRET_KEY` are generated on the host under `/etc/artex` (root-only)
and written into the root-only `.env`.

### Using ARTEX

Over the range VPN, open `http://10.0.2.13:8787`. On the first visit, `/setup` asks for a one-time
setup token, then you choose the console password. Read the token on the host with:

```bash
sudo docker compose -f /opt/artex/docker-compose.yml logs artex | grep "Setup token"
```

The LLM provider is inferred from the key (anthropic); set the model in **System, LLM** or pin
`artex_server_llm_model` in the template. Restart ARTEX with `sudo systemctl restart artex` (this
also picks up a rotated key). Don't run a bare `docker compose up` in `/opt/artex`: it would recreate
the `artex` container without its key. ARTEX runs real exploit tooling in per-task sandbox
containers -- run it only inside the isolated range.

## Summary

- **Templates** define which Ansible roles run on which servers via the **roles** list under each server in `attack_range`.
- **Any Ansible Galaxy role** can be used: list it by name (e.g. `namespace.role_name`). Attack Range installs it and runs it at build time.
- For **local role development**, set `ATTACK_RANGE_LOCAL_ROLES` to map Galaxy names to local paths (see above).
- Use **vars** (dict form) to pass variables to a role. Use **inventory_name** when the role expects a specific host group.
- To define a new configuration, create or edit a template, add the desired Galaxy roles (and vars), and build from that template. No code changes are required.
