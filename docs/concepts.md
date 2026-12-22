[Docs](README.md)

# Concepts

## Templates and documents

A **template** describes a lab. It is a folder of YAML documents, or one YAML file that holds all of them separated by `---`. Every document has the same envelope:

```yaml
apiVersion: v0.1
kind: Server
metadata:
  name: splunk
spec:
  ...
```

There are six kinds. Four describe *what* the lab is, the same on every provider. Their bindings describe *how* one provider realizes it:

| Provider neutral | Provider binding | Describes |
|---|---|---|
| [`Network`](reference/network.md) | [`NetworkBinding`](reference/network-binding.md) | Address space, zones, segments, gateways, outbound paths, perimeter, and filters. The binding picks the region and, for example, a VPC with subnets and security groups. |
| [`Server`](reference/server.md) | [`ServerBinding`](reference/server-binding.md) | One machine: login, network interfaces, bootstrap script, provisioning steps, and the services the web console links to. The binding picks instance size, image, and disk. |
| [`ManagedService`](reference/managed-service.md) | [`ManagedServiceBinding`](reference/managed-service-binding.md) | A resource that is not a machine, such as a static website. The binding picks the cloud offering, such as AWS Amplify. |

Because the provider details live only in the bindings, the same documents can be bound to several providers. A range is always built from a template, and a template binds exactly one provider, so the bundled templates come as one folder per provider.

Before anything runs, Attack Range validates the documents. Every reference must exist, addresses must lie inside their segment, every server needs a binding for the chosen provider, and all bindings must use the same location.

## Ranges

A **range** is one running instance of a template. `build` registers a new range under a fresh UUID, copies the template into the range folder, and creates the infrastructure. You can build the same template several times. Each range is independent.

Later changes to the template don't affect a built range. To change a range, use [`update`](cli.md#update): it merges new or changed documents into the range's copy and applies the difference.

Each range has:

- an **id**, such as `e6fffcb8-1d2c-4b8f-a1f0-...`. Commands take the full id.
- a **name**. It is the `--name` you gave, or the template's network name.
- the **user name** it was built with. Cloud resources are named `<resource>-<first group of the id>-<user name>`, for example `win-e6fffcb8-ada`. Editing `config.yaml` later doesn't rename existing resources. When a provider limits the length of a name, the user name is dropped. Windows computer names are an example.

## Range states

```text
                    ┌────────────────────────────────────────────┐
                    ▼                                            │
 created ──► building ──► wait_for_vpn ──► building ──► built ──┤ update, share, provision
                │               │                         │      │
                ▼               ▼                         ▼      │
           build_failed ◄───────┘ (stop)              destroying ──► destroyed
                │                                         ▲  │
                └──────────────── destroy ────────────────┘  ▼
                                                        destroy_failed
```

| State | Meaning |
|---|---|
| `created` | Registered. The template is being copied. |
| `building` | Terraform or Ansible is running: a build, update, share, or provision. |
| `wait_for_vpn` | The WireGuard gateway is ready. Connect the tunnel and continue. |
| `built` | Done. Every server's provisioning succeeded. |
| `build_failed` | A step failed or was stopped. The infrastructure created so far stays. You can update, provision, or destroy the range. |
| `simulation` | An Atomic Red Team simulation is running on a `built` or `build_failed` range. When the last one ends, the range returns to the state it had before. |
| `destroying` | Terraform is removing the infrastructure. |
| `destroy_failed` | The destroy failed or was stopped. Run `destroy` again. |
| `destroyed` | Gone. The range folder is deleted. |

Rules worth knowing:

- A range that has been `building` for more than 120 minutes is marked `build_failed` the next time a command looks at it.
- A range that is `building` can be destroyed only with `destroy --force`. That stops its Terraform, Ansible, and SSH processes first. Use the same option for a range stuck in `destroying`, for example after the API container restarted.
- While a range is `simulation`, more simulations can start on its other servers, but update, share, and provision wait until it returns. If the API stops during a simulation, the range returns to its earlier state on the next API request.
- `stop` ends whatever runs for a range without removing anything. See [`stop`](cli.md#stop).
- `range.yaml` records every state change with its time and error. `get` and the web console show this history.

## The WireGuard gateway

Every range gets one extra server: a small Ubuntu machine with a public address that runs WireGuard. It is not part of your template. Attack Range adds it to the internet-facing segment.

Your servers usually sit on a private segment without public addresses. Ansible, your browser, and your RDP client reach them through the tunnel to the gateway. That is why every build stops in `wait_for_vpn` until you connect. [Networking and the VPN](networking.md) explains the details.

## User name and password

`attack-range init` stores one user name and one password in `~/.attack_range/config.yaml`. They are used in three places:

- **Web console and API**: you log in with them. The API key is stored next to them.
- **Templates**: `$USER$` and `$PASSWORD$` in a document or bootstrap file are replaced with these values when a range is loaded. The template files keep the tokens.
- **Resource names**: the user name is part of every cloud resource name.

`init` replaces all three values and refuses while any range is `built`. Destroy those ranges first, because their servers still use the old password.

## The home folder

Everything Attack Range stores lives in `~/.attack_range`, or in the folder that `ATTACK_RANGE_HOME` names.

```text
~/.attack_range/
├── config.yaml                 # user_name, password, api_key (readable only by you)
├── images.yaml                 # Azure images created by `upload`
├── templates/<name>/           # templates saved in the web console or with POST /templates
├── uploads/<id>/               # disk images received from the browser
├── logs/images/                # one log per image upload or delete
└── ranges/<range id>/
    ├── range.yaml              # name, user, provider, location, state, outputs, history
    ├── documents/              # the range's copy of the template
    │   ├── user-data/          # bootstrap files the documents use
    │   └── content/            # managed service content
    ├── keys/                   # SSH key pair of the range. The private key stays here.
    ├── wireguard/client.conf   # your WireGuard client configuration
    │   └── peers/              # peers.yaml and one <name>.conf per share
    ├── terraform/              # generated Terraform code (and state with --local-state)
    ├── ansible/                # inventory, playbooks, role checkouts, outputs, results
    └── logs/                   # one log per command
```

After a successful destroy, the whole range folder is deleted, including its keys and WireGuard configurations.

## Command logs

Every build, continue, update, share, provision, and destroy writes its output to `ranges/<range id>/logs/<UTC time>-<command>.log`, whether it runs from the CLI or the API. Image uploads and deletes write to `logs/images/`.

- The CLI prints the log path when a command starts, so you can `tail -f` it from another terminal.
- Each line starts with its UTC time.
- The last line says how the command ended, for example `=== attack-range build finished: built ===`. A log without that line is still running, or its process was killed.
- The web console shows these logs on the range page and follows a running log as it grows.
