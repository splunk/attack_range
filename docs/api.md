[Docs](README.md)

# REST API

The API serves the CLI commands over HTTP. The web console uses it, and you can script against it.

```bash
uv run attack-range-api        # or: cd docker && docker compose up -d
```

| URL | What |
|---|---|
| <http://127.0.0.1:8000/openapi/elements> | Interactive API documentation |
| <http://127.0.0.1:8000/openapi/openapi.json> | OpenAPI document |

The API listens on `127.0.0.1:8000`. `ATTACK_RANGE_API_HOST` and `ATTACK_RANGE_API_PORT` change that. `ATTACK_RANGE_CORS_ORIGINS` lists extra browser origins, comma-separated, that may call it directly.

## Authentication

Send the API key in the `X-API-Key` header with every request, except `POST /user/login` and the documentation. The key is `api_key` in `~/.attack_range/config.yaml`, created by `attack-range init`.

```bash
# Exchange the user name and password for the key
curl -s -X POST localhost:8000/user/login \
  -H 'Content-Type: application/json' \
  -d '{"user": "ada", "password": "..."}'

export KEY=...
curl -s localhost:8000/ranges -H "X-API-Key: $KEY"
```

The API reads `config.yaml` on every request, so a new key from `init` works without a restart.

## How long-running commands work

Build, update, share, provision, destroy, and image commands take minutes. Their endpoints return **`202 Accepted`** right away, with the range in `building` or `destroying` and a `log_id`. The work runs in the background.

1. Poll `GET /ranges/{range_id}` to watch the state.
2. Read the log with `GET /ranges/{range_id}/logs/{log_id}?offset=N`. The response holds the text from byte `N`, the next `offset`, and whether the log is `finished`. Request it again with the returned `offset` to follow the command.

A change that doesn't alter any document returns `200` right away.

**The VPN step.** On AWS, Azure, and GCP, a build moves from `building` to `wait_for_vpn`, and `GET /ranges/{range_id}` then includes `wireguard_config`. Turn that tunnel on, then call `POST /ranges/{range_id}/continue`. The API checks that the tunnel reaches the gateway and returns `409` when it doesn't. The range goes back to `building` and ends as `built` or `build_failed`.

Destroy and image delete don't ask for confirmation. The request is the confirmation.

## Example: build and destroy a range

```bash
# Start a build from a bundled template
curl -s -X POST localhost:8000/ranges -H "X-API-Key: $KEY" \
  -H 'Content-Type: application/json' \
  -d '{"template": "aws/ar_aws_splunk_minimal", "name": "smoke-test"}'
# -> 202 {"range_id": "e6fffcb8-...", "state": "building", "log_id": "...", ...}

# Wait for wait_for_vpn, import wireguard_config, then continue
curl -s localhost:8000/ranges/$ID -H "X-API-Key: $KEY"
curl -s -X POST localhost:8000/ranges/$ID/continue -H "X-API-Key: $KEY"

# Remove it again
curl -s -X POST localhost:8000/ranges/$ID/destroy -H "X-API-Key: $KEY"
```

## Paths and files in requests

A build always names a `template`: a bundled template as `provider/name`, or one you saved with `POST /templates`. A build with a `location` is refused with `422`, and an unknown template returns `404`.

A `location` in `add` or `change`, and a `vhd` in an upload, is a path **on the machine that runs the API**. With Docker, that is a path inside the container, such as `/app/templates/aws/ar_aws_splunk_minimal`. `add` and `change` can also send the files themselves in `documents`, a mapping from file name (`.yaml`, `.yml`, or `.json`) to its text.

## Endpoints

### Ranges

| Method | Path | Does |
|---|---|---|
| `POST` | `/ranges` | Build from a template. Body: `template`, and optionally `name`, `sets`, `local_state`. Returns `202`. |
| `GET` | `/ranges` | List ranges. `?all=true` includes destroyed ones. |
| `GET` | `/ranges/{range_id}` | One range: network, servers, services, shares, provisioning results, files, history, and `wireguard_config` while waiting for the VPN. `404` once it is destroyed. |
| `POST` | `/ranges/{range_id}/continue` | Continue a build after the tunnel is on |
| `POST` | `/ranges/{range_id}/add` | `update add`. Body: `location` or `documents`, and `sets`. |
| `POST` | `/ranges/{range_id}/change` | `update change`. Body: `location`, `documents`, or `sets` alone. |
| `POST` | `/ranges/{range_id}/remove` | `update remove`. Body: `files`. |
| `POST` | `/ranges/{range_id}/share` | `share`. Body: `name`, `source`. The configuration then appears under `shares` in `GET /ranges/{range_id}`. |
| `POST` | `/ranges/{range_id}/unshare` | `unshare`. Body: `name`, `keep_source`. |
| `POST` | `/ranges/{range_id}/provision` | Run the roles of servers again. Body: `servers`. |
| `GET` | `/atomics` | Every technique with atomic tests: its name, tactics, and tests (number, name, guid, executor, platforms), and the tactics in kill-chain order, read from the atomic-red-team index on GitHub. Optional: `?repository=&branch=`. `502` when GitHub cannot be reached. |
| `GET` | `/atomics/{technique}` | A technique's ATT&CK description and atomic tests (guid, name, platforms, executor, input arguments), read from GitHub. Optional: `?repository=&branch=`. `502` when GitHub cannot be reached. |
| `POST` | `/ranges/{range_id}/simulations` | Run Atomic Red Team on one server. Body: `server`, `technique`, and `guids`, the atomic tests to run (leave it out to run them all). Optional: `repository`, `branch`, `input_args`. Returns `202` with the simulation `running`. The range is `simulation` while any of its simulations runs, then returns to the state it had before. Each atomic test stops after 5 minutes. Each result has an `outcome` (`succeeded`, `errors`, `failed`, `timed_out`, `not_run`) and the `issues` found in its output: a test that exits 0 but prints errors has the outcome `errors`. |
| `GET` | `/ranges/{range_id}/simulations` | The range's simulations, newest first, without each atomic's output |
| `GET` | `/ranges/{range_id}/simulations/{simulation_id}` | One simulation with the output of each atomic test. Poll it until `status` is `succeeded` or `failed`. |
| `POST` | `/ranges/{range_id}/stop` | Stop the running command. When the response returns, the range is `build_failed` or `destroy_failed` with the error `stopped`. |
| `POST` | `/ranges/{range_id}/destroy` | Destroy. `?force=true` also destroys a range that is `building` or `destroying`. |
| `GET` | `/ranges/{range_id}/logs` | The range's command logs, newest first |
| `GET` | `/ranges/{range_id}/logs/{log_id}` | Read a log from `?offset=N` |

Commands that run Terraform accept a `terraform` field (body) or parameter (query) naming the Terraform binary.

### Templates

| Method | Path | Does |
|---|---|---|
| `GET` | `/templates` | Bundled and saved templates |
| `GET` | `/templates/{name}` | One template with its documents. Bundled ones are named `provider/name`. |
| `POST` | `/templates` | Save a template. Body: `name`, and `documents` (JSON objects in camelCase) or `document_files` (file name to YAML text), plus `files` for bootstrap scripts. |

### Images

| Method | Path | Does |
|---|---|---|
| `GET` | `/images` | Images uploaded from this machine |
| `POST` | `/images` | Upload a disk image to Azure. Body: `vhd`, `region`, `os_type`, `generation`. Returns `202`. |
| `DELETE` | `/images?image=...` | Delete an image and its resource group. Returns `202`. |
| `POST` | `/images/uploads` | Start sending a file from a browser. Body: `name`, `size`. An unfinished upload of the same file resumes. |
| `GET` | `/images/uploads/{upload_id}` | How many bytes were received |
| `PUT` | `/images/uploads/{upload_id}?offset=N` | Append the raw body at `offset`, which must equal the bytes received so far |
| `DELETE` | `/images/uploads/{upload_id}` | Discard a received file |
| `GET` | `/images/logs` | Upload and delete logs, newest first |
| `GET` | `/images/logs/{log_id}` | Read an image log from `?offset=N` |

A file sent through `/images/uploads` lands in `~/.attack_range/uploads/{upload_id}/`. Pass its `path` from the upload response as `vhd` to `POST /images`.

### User and configuration

| Method | Path | Does |
|---|---|---|
| `POST` | `/user/login` | Return the API key for the stored user name and password. No key needed. |
| `POST` | `/init` | Replace the user name, password, and API key. The response holds the new key. |

## Errors

Errors return `{"error": "<message>"}`.

| Status | Meaning |
|---|---|
| `400` | The request or a document is invalid, for example a reference to a segment that doesn't exist |
| `401` | The API key is missing or wrong |
| `404` | The range, template, image, or log doesn't exist |
| `409` | The range's state doesn't allow the command, for example `continue` on a range that isn't waiting for the VPN, or before the tunnel reaches the gateway |
