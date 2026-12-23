# artex_server

Runs [ARTEX](https://github.com/BaaRai/ARTEX) — a self-hosted, LLM-driven autonomous
penetration-testing platform — in Docker Compose on its own Ubuntu host in the range.

ARTEX is open source, so this role ships none of its code: the VM clones the public repo at
`artex_server_version` and builds the images locally. A planner splits a goal into intents and
workers run real tools in per-task sandbox containers (the runner mounts the host Docker socket).

## Secrets

The Anthropic API key is **never written to disk**. `/usr/local/sbin/artex-up` fetches it from GCP
Secret Manager through the VM's attached service account at start time and exports it into the
`docker compose` process environment only; Docker then holds it in the `artex` container's config.
Start/refresh ARTEX with `sudo systemctl restart artex` (or `sudo artex-up`) rather than a bare
`docker compose up`, or the container is recreated without its key.

`POSTGRES_PASSWORD`, `ARTEX_RUNNER_TOKEN` and `ARTEX_SECRET_KEY` are generated once on the host
under `/etc/artex` (root-only, 0600) and written into the root-only `.env`.

### Prerequisites

1. Create the Anthropic key secret in Secret Manager (shared with PentestGPT):

   ```bash
   printf '%s' "$ANTHROPIC_API_KEY" | gcloud secrets create anthropic-api-key --data-file=-
   ```

2. Give the host's service account read access and attach it to the host via
   `service_account_email` in the template (see `docs/source/ansible-roles.md`):

   ```bash
   gcloud secrets add-iam-policy-binding anthropic-api-key \
     --member="serviceAccount:kali-agent@PROJECT.iam.gserviceaccount.com" \
     --role="roles/secretmanager.secretAccessor"
   ```

## Access and first-run setup

The console is published on `ARTEX_BIND_ADDR:8787` (default `0.0.0.0`, reachable over the range VPN
at `http://<host-ip>:8787`). The recording proxy (`:8788`) and Postgres stay internal.

ARTEX starts without an operator. On the first visit, `/setup` asks for a one-time setup token
printed in the logs, then you choose the console password:

```bash
sudo docker compose -f /opt/artex/docker-compose.yml logs artex | grep "Setup token"
```

`http://127.0.0.1:8787/api/health` returns `{"ok":true}` without a session.

## Key variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `artex_server_repo` | `https://github.com/BaaRai/ARTEX.git` | Public repo cloned on the VM |
| `artex_server_version` | `main` | Branch/tag/commit (pin a commit for reproducible builds) |
| `artex_server_anthropic_secret` | `anthropic-api-key` | Secret Manager secret with the Anthropic key |
| `artex_server_bind_addr` | `0.0.0.0` | Console bind address (`127.0.0.1` = host-local) |
| `artex_server_llm_provider` | `anthropic` | LLM provider (the key alone also infers this) |
| `artex_server_llm_model` | `""` | Model id, or empty for ARTEX's default |

ARTEX is offensive tooling: it runs real exploit tools and spawns sandbox containers. Run it only in
an authorized, isolated range.

## LLM key: the env config vs. profiles

The Anthropic key reaches ARTEX as the `ANTHROPIC_API_KEY` env var, which backs ARTEX's **global
LLM config**. ARTEX's precedence is **active DB profile > env**: at startup it uses the active
(default) profile if one exists, and only falls back to the env config when **no profile is the
default**. So:

- **To use the Secret Manager key, leave the console's System -> LLM Profiles list empty.** The engine
  then runs the global/env config. Pin the model with `artex_server_llm_model` (the template sets
  `claude-opus-5-5`); the log line `[engine] LLM configured from env: anthropic / <model>` confirms it.
- **Do not create a profile for the Secret Manager key.** A profile stores its *own* key; a blank-key
  profile does **not** fall back to the env key, and because it becomes the active default it *overrides*
  the env key -- the engine then has no usable key. (If a keyless profile is already active, it cannot be
  deleted in the UI until another profile is active; clear `is_default` on it, or delete its
  `llm_profiles` row, in Postgres, then restart ARTEX.)
- Profiles are for when you deliberately want several named LLMs (e.g. multi-provider rotation); each
  needs its own key pasted into the UI (stored encrypted in the DB with `ARTEX_SECRET_KEY`).

