# Attack Range v6 documentation

![Attack Range logo](attack_range.png)

The Splunk Attack Range builds instrumented lab environments for detection development and testing. You describe a lab in a few provider-neutral YAML documents, and Attack Range creates it on AWS, Azure, or Google Cloud (GCP) with Terraform, configures the machines with Ansible, and sends their logs to Splunk.

```text
 template (YAML)  ──►  Terraform  ──►  WireGuard gateway  ──►  Ansible roles  ──►  built range
 Network, Server,      network,        you connect the         Splunk, Windows,     servers send
 and their bindings    servers         VPN tunnel              AD, tools ...        data to Splunk
```

You can drive Attack Range three ways, and all three share the same ranges on disk:

- **Web console**: build ranges from templates, follow live logs, share access, and upload images.
- **CLI**: `attack-range build`, `update`, `destroy`, and the other commands.
- **REST API**: the same commands over HTTP, with an OpenAPI description.

## What changed in v6

v6 is a rewrite. If you used an earlier version, expect these differences:

| Earlier versions | v6 |
|---|---|
| One `attack_range.yml` config file with provider-specific sections | A **template**: a folder of small documents (`Network`, `Server`, and a binding per provider) |
| A fixed set of server types (Splunk, Windows, Linux, Kali, ...) | Any number of servers. Each one lists the Ansible roles that configure it. |
| One range per config | Every `build` registers a new range with its own id. One template can run several times. |
| Built-in `simulate` and `replay` commands | Atomic Red Team runs from the web console's Adversary Simulation tab or `POST /ranges/{range_id}/simulations`. The `attack_range_atomic_red_team` role can also run as a provisioning step. `replay` is not ported yet. |
| Optional VPN | AWS, Azure, and GCP ranges always get a WireGuard gateway. Private servers are reached only through it. |

## Contents

**Get started**

- [Getting started](getting-started.md): install with Docker or uv, and build your first range
- [Concepts](concepts.md): templates, ranges, range states, the VPN gateway, and the home folder

**Use Attack Range**

- [Web console](web-console.md): build, watch, share, and destroy ranges in the browser
- [CLI reference](cli.md): every `attack-range` command and option
- [REST API](api.md): authentication, long-running commands, and endpoints
- [Templates](templates.md): the bundled templates and how to write your own
- [AI-assisted template development](ai-assisted-templates.md): have Claude Code write a template, with the Ansible Galaxy MCP server and the Ansible skills
- [Networking and the VPN](networking.md): network layout, WireGuard, the perimeter, and routes
- [Sharing a range](sharing.md): give someone their own WireGuard configuration
- [Provisioning](provisioning.md): Ansible steps, order, results, and outputs
- [Ansible roles](ansible-roles.md): the roles in `ansible_roles/` and their variables
- [Custom images](images.md): upload disk images to Azure
- [Terraform](terraform.md): generated code, state, SSH keys, and tags

**Template reference**

- [Overview and conventions](reference/README.md)
- [Network](reference/network.md) and [NetworkBinding](reference/network-binding.md)
- [Server](reference/server.md) and [ServerBinding](reference/server-binding.md)
- [ManagedService](reference/managed-service.md) and [ManagedServiceBinding](reference/managed-service-binding.md)
- [References](reference/references.md): `${server...}`, `${service...}`, and `${output...}`

**Develop**

- [Develop](development.md): code layout, extending Attack Range, working on roles
- [Contributing](CONTRIBUTING.md)

## Support

- Report bugs and request features in the [GitHub issue tracker](https://github.com/splunk/attack_range/issues).
- Ask questions in [#security-research](https://splunk-usergroups.slack.com/archives/C1S5BEF38) on the [Splunk user groups Slack](http://splunk-usergroups.slack.com).
