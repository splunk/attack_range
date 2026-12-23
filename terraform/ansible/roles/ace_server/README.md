# ace_server (bundled role)

Runs ACE (Adversary Chain Engine) with Docker Compose on its own Ubuntu host in the range.
ACE's source lives in a **private** repository and is never copied into this repo. The role
gets it onto the range host one of two ways:

- **Local copy (default in the template):** set `ace_server_local_src` to an ACE git checkout
  the Ansible controller can see. The SAR docker compose mounts `../../ACE` read-only at
  `/ace-src`. The role copies the committed tree at `ace_server_local_ref` with `git archive`, so
  uncommitted edits and ignored files (`.env`, `node_modules`) are left out, and no GitHub
  credentials reach the VM.
- **Clone on the VM:** leave `ace_server_local_src` empty and set `ace_server_repo`; the host
  clones over SSH with a read-only deploy key from **GCP Secret Manager**, then deletes the key.

This role contains only the glue: Docker install, secret fetch,
`.env`, start scripts and a systemd unit.

The role ships in this repository (a dot-free role name under `terraform/ansible/roles/`), so
Attack Range uses it directly and does not install it from Ansible Galaxy.

## Secrets

| What | Where it comes from | Where it ends up |
|---|---|---|
| GitHub deploy key (clone mode only) | Secret Manager (`ace-deploy-key`), fetched once at build | Temp dir, deleted after the clone |
| Anthropic API key | Secret Manager (`ace-anthropic-api-key`), fetched by `ace-up` each start | Process env of `docker compose`, then the backend container's env. Never in `.env`, the range config or the build log |
| R2 access key id / secret (optional) | Secret Manager, fetched by `ace-up` | As the Anthropic key |
| `JWT_SECRET`, Postgres password | Generated on the host (`openssl rand`) | `/etc/ace/*` and `/opt/ace/.env`, root-only (0600) |

## Prerequisites (one-time, per GCP project)

See `docs/source/ansible-roles.md` ("ACE with Secret Manager"). In short: store ACE's Anthropic
key as `ace-anthropic-api-key` and grant the host's service account
`roles/secretmanager.secretAccessor` on it. For local-copy mode, clone ACE beside `attack_range`.
For clone mode, also add a read-only deploy key to the ACE repo and store its private half as
`ace-deploy-key`, readable by the same service account.

## What it does

1. Installs Docker Engine and the Compose plugin from Docker's apt repo.
2. Installs `/usr/local/sbin/ace-secret` and checks the VM can read the Anthropic key.
3. Copies ACE from the controller's checkout, or clones it with the deploy key and deletes the key.
4. Generates the JWT and Postgres secrets, writes `.env`, and binds Postgres to loopback
   with a `docker-compose.override.yml`.
5. Vendors the MITRE ATT&CK bundle with ACE's own digest-checked script.
6. Builds the images, installs `/usr/local/sbin/ace-up` and an `ace` systemd unit, starts ACE,
   waits for `/healthz`, and creates the admin operator.

## Using it

Over the range VPN, open `http://10.0.2.13:5173` and log in with `ace_server_admin_email` /
`ace_server_admin_password`. The API is on port 8000.

On the box, start or refresh ACE with `sudo systemctl restart ace` (or `sudo ace-up`). Do not run
a bare `docker compose up` in `/opt/ace`: it would recreate the backend without its key.

## Variables

See `defaults/main.yml`. Most useful:

- `ace_server_local_src` / `ace_server_local_ref`: controller path of an ACE checkout, and the
  ref to copy (default `HEAD`).
- `ace_server_repo` / `ace_server_version`: for clone mode, `git@github.com:OWNER/REPO.git` and a
  branch, tag or commit.
- `ace_server_anthropic_secret`, `ace_server_deploy_key_secret`: Secret Manager secret ids.
- `ace_server_s3_bucket` / `ace_server_s3_endpoint_url`: set to use Cloudflare R2; empty keeps
  artefacts on the host.
- `ace_server_admin_email` / `ace_server_admin_password`: the first admin operator.

## Caveats

- ACE's compose runs its dev servers (uvicorn `--reload`, Vite). Fine for a lab, not hardened.
- Anyone with root or `docker` group access on the host can read the key with `docker inspect`.
  Use a dedicated Anthropic key with a spend limit.
