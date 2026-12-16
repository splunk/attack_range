[Docs](README.md)

# Provisioning

After Terraform creates the machines, Attack Range configures them with Ansible. Each `Server` document lists its own steps under `provisioning`. There is no fixed set of server types: a server is whatever its roles make it.

## A provisioning step

```yaml
provisioning:
  - type: ansible
    role: attack_range_windows
    repository: https://github.com/splunk/attack_range
    revision: ar_v6
    rolePath: ansible_roles/attack_range_windows
    vars:
      attack_range_windows_password: $PASSWORD$
      attack_range_windows_splunk_ip: 10.0.2.10
```

Each step runs one role. Several roles are several steps, and they run in list order.

| Field | Meaning |
|---|---|
| `role` | Role name. Without `repository`, the role is installed from Ansible Galaxy, for example `geerlingguy.docker`. |
| `repository`, `revision`, `rolePath` | Clone this `https` git repository at a branch or tag, and use the role in `rolePath` (the repository root when omitted). |
| `vars` | Role variables. `$USER$`, `$PASSWORD$`, and [references](reference/references.md) such as `${server.splunk.privateIp}` are filled in. |
| `collections` | Ansible collections to install first, such as `ansible.windows` or `community.general` |
| `groups` | Inventory groups the server joins, for roles that branch on group membership |
| `environment` | Environment variables for the role, including tasks it delegates to the controller |
| `after` | Servers whose provisioning must finish first. See [Order](#order). |
| `connection` | `local` runs the role on the controller instead of over SSH or WinRM. Use it for appliances without an Ansible login, such as the Cisco FMC, which the role configures through its REST API. |
| `outputs` | Keys of the `ar_outputs` fact the role sets, for managed services to read. See [Outputs](#outputs). |

The [Server reference](reference/server.md#provisioning) lists every field and rule.

> [!NOTE]
> The roles in this repository's `ansible_roles/` folder are not read from your clone. Templates clone them from GitHub with `repository`, `revision`, and `rolePath`. To try a change to a role, push it to a branch or fork, and point `repository` and `revision` at it.

`type: python` steps pass validation, but v6 doesn't run them yet.

## How Ansible connects

Ansible runs on the machine that runs Attack Range, the *controller*. With Docker, that is the API container. It connects to each server's private address through the WireGuard tunnel:

| Server `access` | Connection |
|---|---|
| `username` only | SSH with the range's key from `ranges/<id>/keys/` |
| `sshKey: <path>` | SSH with that private key |
| `password` | SSH with a password |
| `password` and `winrm` | WinRM. The bootstrap script must enable WinRM. The bundled `win.ps1` does that. |

## Order

Servers that don't depend on each other are provisioned **at the same time**, each in its own `ansible-playbook` run. The log prefixes every line with the server's name.

`after` makes a server wait:

```yaml
# win.server.yaml: join the domain once the domain controller is ready
- type: ansible
  role: attack_range_domain_join
  after: [win-dc]
```

The server starts once every server it names has finished successfully. When a server fails, the servers that wait for it don't start, and they are reported as `not_started`. Other servers carry on. A cycle in `after` is reported as an error.

## Results

Attack Range records how each role of each server ended: succeeded, failed, or not run, with the counts of `ok`, `changed`, `failed`, and `skipped` tasks and the failed task's message. A failure that a `rescue` block handled, or that `ignore_errors` allowed, doesn't fail the role.

`get` prints these results, and the **Provisioning** tab of the range page shows them. The range is `built` only when every server's last provisioning succeeded.

## Running roles again

```bash
attack-range provision <RANGE_ID> win
```

`provision` runs the roles of the named servers again, with the documents and infrastructure unchanged. Use it after you fix a role, or to retry a server that failed. In the web console, select the servers on the **Provisioning** tab.

`update` also provisions, but only the servers whose `Server` or `ServerBinding` document was added or changed. A change to a server's `services` alone doesn't run its roles.

## Outputs

A role can publish values for managed services to use, such as the site id that a Matomo install created. The role sets the `ar_outputs` fact, and the step lists the keys:

```yaml
# in the role
- ansible.builtin.set_fact:
    ar_outputs:
      site_id: "{{ matomo_site_id.stdout | int }}"
      url: "https://{{ matomo_domain }}/"
```

```yaml
# in the Server document
provisioning:
  - type: ansible
    role: attack_range_matomo
    outputs: [site_id, url]
```

After the play, the values are stored with the range, and a managed service reads them as `${output.matomo.site_id}`. Other servers can't read outputs. Use `after` and fixed addresses to coordinate servers instead. See [References](reference/references.md).

## Bootstrap scripts

A bootstrap script runs when the machine first boots, before Ansible connects. AWS delivers it as user data, Azure as custom data, and GCP as a startup script in the instance metadata. Use it for what Ansible needs, such as enabling WinRM on Windows, or for appliances that read a first-boot configuration, such as the Cisco FMC and FTD in `ar_azure_cisco_lab`.

```yaml
bootstrap:
  userData: win.ps1
```

`win.ps1` is built in: it reads `attack_range_infrastructure/config/user_data/win.<provider>.ps1`. Any other name is read from the template's `user-data/` folder. When `bootstrap` is omitted, a built-in file named `<server>.<provider>.*` is used if one exists. VMware doesn't deliver bootstrap scripts.

## Running attacks

v6 has no `simulate` command yet. To run Atomic Red Team tests, add the `attack_range_atomic_red_team` role as a step on a Windows or Linux server, with the techniques to run:

```yaml
- type: ansible
  role: attack_range_atomic_red_team
  repository: https://github.com/splunk/attack_range
  revision: ar_v6
  rolePath: ansible_roles/attack_range_atomic_red_team
  after: [splunk]
  vars:
    ar_atomic_red_team_techniques: [T1003.001, T1059.001]
```

On a built range, add the step with `update change` and the edited server file, or run it again later with `provision`. See [Ansible roles](ansible-roles.md#attack_range_atomic_red_team).
