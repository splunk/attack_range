# vectr_server

Runs [VECTR](https://github.com/SecurityRiskAdvisors/VECTR) Community Edition — Security Risk
Advisors' purple-team planning and coverage-tracking platform — in Docker Compose on its own
Ubuntu 22.04 host.

VECTR CE is free and self-hosted, so nothing from it is vendored into this repo: the VM downloads
the official release zip (which ships `docker-compose.yml`, `.env`, and a readme), patches the
`.env`, and runs `docker compose up -d`. There is no build step and no API key.

## What the role does

1. Installs Docker Engine + the Compose v2 plugin from Docker's apt repo.
2. Asserts the host is x86-64 (VECTR does not support ARM).
3. Downloads `sra-vectr-runtime-<version>-ce.zip` from the VECTR GitHub releases and unpacks it to
   `/opt/vectr`.
4. Generates `POSTGRES_PASSWORD`, `VECTR_DATA_KEY`, `JWS_KEY` and `JWE_KEY` once on the host
   (root-only, under `/etc/vectr`) and writes them into the `.env`.
5. Sets `VECTR_HOSTNAME`, `VECTR_PORT`, `POSTGRES_USER`, `POSTGRES_DB` and `COMPOSE_PROJECT_NAME`
   in the `.env`.
6. Starts the stack and waits for the HTTPS listener.

## Accessing VECTR

VECTR is **HTTPS-only**, and its TLS is served by Caddy's internal CA — which only issues a working
cert for a **hostname**, not a bare IP (an IP makes the TLS handshake fail with `internal error`).
So VECTR must be reached by a resolvable hostname. This role:

- defaults `vectr_server_hostname` to `vectr.range.local`, and
- adds `<private-ip> vectr.range.local` to the **VM's** `/etc/hosts` so the host resolves it with no
  DNS server.

To browse it from your Mac over the range VPN, add the same line to **your Mac's** `/etc/hosts`:

```
10.0.2.20  vectr.range.local
```

then open `https://vectr.range.local:8081`. The cert is self-signed, so your browser will warn.
Default first-boot login:

- user: `admin`
- password: `11_ThisIsTheFirstPassword_11`

**Change the password immediately** in the profile menu — it is published in VECTR's docs.

Override `vectr_server_hostname` with a real FQDN if you run DNS for the range.

## Pulling data out (for RLVR / analysis)

VECTR exposes a GraphQL API at `https://<hostname>:<port>/sra-purpletools-rest/graphql`, authed with
an API key you create in the UI (Profile → API Key). The header is `Authorization: VEC1 <id>:<secret>`
and every query names its environment via a `db:` argument. This is the hook for exporting
assessment/telemetry data programmatically.

## Key variables (see `defaults/main.yml`)

| Variable | Default | Notes |
|---|---|---|
| `vectr_server_version` | `9.14.0` | CE release tag; bump to the latest from the Releases page. |
| `vectr_server_port` | `8081` | HTTPS listener. |
| `vectr_server_hostname` | `vectr.range.local` | Added to the VM's `/etc/hosts`; add to clients too. A bare IP won't work (TLS). |
| `vectr_server_dir` | `/opt/vectr` | Install path. |
| `vectr_server_up_timeout` | `1200` | First-run image pull can be slow. |

## Requirements

Ubuntu 22.04, **x86-64**, 4+ vCPU, **8 GB+ RAM**, 100 GB+ disk, and outbound access to GitHub and
Docker Hub. `e2-standard-4` meets this.
