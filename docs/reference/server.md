[Docs](../README.md) › [Template reference](README.md)

# Server

A Server is one guest attached to a [Network](network.md). It names segments. The [NetworkBinding](network-binding.md) realizes each segment as a subnet or a port group, and a [ServerBinding](server-binding.md) places this guest there.

The same Server document can be bound to AWS, Azure, GCP, or VMware. Instance type, image, disk, and placement belong to the ServerBinding.

## Envelope

| Field | Required | Meaning |
|---|---|---|
| `apiVersion` | yes | `v0.1` |
| `kind` | yes | `Server` |
| `metadata.name` | yes | Name of this server. A ServerBinding refers to this name. The guest hostname is this name. |

`metadata.name` matches `[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?`.

## Spec

| Field | Required | Meaning |
|---|---|---|
| `network` | yes | `metadata.name` of the network. |
| `access` | yes | Login identity for the guest. |
| `interfaces` | yes | One or more attachments to segments. The first entry is the primary interface. A GCP binding accepts exactly one. |
| `bootstrap` | no | Guest bootstrap file. Delivery depends on the ServerBinding provider. |
| `provisioning` | no | Ordered steps run on the guest after it accepts the connection in `access`. |
| `services` | no | Services the web console lists for this server, with a link and credentials. |

### Access

`access` is the account and the credential the provisioner uses to connect. Set `password` or `sshKey`, not both. When neither is set, the connection uses the range SSH key.

| Field | Required | Meaning |
|---|---|---|
| `access.username` | yes | Account name on the guest. |
| `access.password` | no | Login password, for SSH or, with `winrm`, for WinRM. `$PASSWORD$` is replaced with the password from `config.yaml`. Mutually exclusive with `sshKey`. |
| `access.sshKey` | no | SSH private key used to connect. `range` is the key generated for the range. Any other value is a path to a private key. Mutually exclusive with `password`. Defaults to `range`. |
| `access.winrm` | no | WinRM settings. Set this to provision a Windows guest. The connection then uses `password`. |
| `access.winrm.port` | no | WinRM port. Default `5985`. |
| `access.winrm.scheme` | no | `http` or `https`. Default `http`. |
| `access.winrm.transport` | no | `basic`, `ntlm`, `credssp`, or `kerberos`. Default `basic`. |
| `access.winrm.certValidation` | no | `ignore` or `validate`. Default `ignore`. |
| `access.winrm.timeoutSeconds` | no | WinRM operation timeout in seconds. Default `600`. |
| `access.authorizedKeys` | no | Extra SSH public keys installed for this account. These are not the connection key. |

```yaml
access:
  username: ubuntu
  sshKey: range
```

```yaml
access:
  username: Administrator
  password: $PASSWORD$
  winrm:
    port: 5985
    scheme: http
    transport: basic
    certValidation: ignore
    timeoutSeconds: 600
```

### Interfaces

| Field | Required | Meaning |
|---|---|---|
| `interfaces[].name` | yes | Unique on this server. |
| `interfaces[].segment` | yes | Segment in `network`. This is the attachment. |
| `interfaces[].address` | yes | A host address inside that segment, or `auto`. |
| `interfaces[].public` | no | `true` requests a public address. Legal only when the segment's zone exposure is `internet`. |
| `interfaces[].filters` | no | Filter names on this interface, in addition to the filters named by its segment. |

A name in `filters` is a filter on `network`. The effective set and the perimeter are defined in [Network](network.md). The NetworkBinding realizes that set.

### Bootstrap

| Field | Required | Meaning |
|---|---|---|
| `bootstrap.userData` | yes, when `bootstrap` is set | File name of the guest bootstrap, including its extension. |

The value is a file name such as `win.ps1` or `app-1.ps1`. It has an extension and no path separator. When `bootstrap` is omitted, a file named `<server>.<provider>.*` in [`attack_range_infrastructure/config/user_data`](../../attack_range_infrastructure/config/user_data) is used, so a server named `win` on Azure reads `win.azure.ps1`. A set name such as `win.ps1` is read from that same directory as `win.aws.ps1`, `win.azure.ps1`, or `win.gcp.ps1` when that file exists. Any other name is read from `user-data/` next to the template documents. Attack Range hands the contents to the provider.

AWS delivers the file contents as instance user data. Azure delivers them as custom data. GCP delivers them as instance metadata: `windows-startup-script-ps1` on Windows, and `startup-script` (or `user-data` for a `#cloud-config` file) on Linux. VMware v0.1 sets the guest address and hostname through guest customization and does not deliver `userData`. A template used on VMware already contains the guest setup.

```yaml
bootstrap:
  userData: app-1.ps1
```

### Provisioning

`provisioning` is a list of steps. Ansible runs them in order after the guest booted and accepts the connection in `access`. Each step has a `type` of `ansible` or `python`. [Provisioning](../provisioning.md) explains how steps run, in which order servers start, and how results are reported.

An `ansible` step runs one role against the guest. Several roles are several steps, in list order.

| Field | Required | Meaning |
|---|---|---|
| `role` | yes | Ansible role name. A namespace prefix is written `namespace.role`, for example `geerlingguy.docker`. Without `repository`, the role is installed from Ansible Galaxy. With `repository`, this is the name the cloned role is installed as. |
| `repository` | no | `https` git repository to clone instead of installing from Ansible Galaxy. |
| `revision` | no | Branch or tag to clone. Requires `repository`. |
| `rolePath` | no | Directory of the role inside `repository`, a relative path without `..`. Requires `repository`. Omitted means the repository root is the role. |
| `connection` | no | `ssh` (default, or WinRM when `access.winrm` is set) or `local`. `local` runs the role on the controller, for an appliance that has no Ansible login. The role reaches the guest over the network, for example through a REST API. |
| `groups` | no | Inventory groups this guest joins before the role runs. Not `all` or `ungrouped`. |
| `collections` | no | Ansible collections installed before the role, for example `community.general`. |
| `environment` | no | Environment variables for this role. These also apply to tasks the role delegates to localhost. Keys are identifiers and values are non-empty. |
| `after` | no | Servers whose provisioning must finish successfully before this server starts. The lists of all steps of a server are combined. |
| `vars` | no | Mapping of variable names to values passed to that role. `$USER$` and `$PASSWORD$` in a value are replaced with the user name and password from `config.yaml`. Values and `environment` may hold `${server...}` and `${service...}` [references](references.md). |
| `outputs` | no | Keys of the `ar_outputs` fact the role sets. After the play, each key can be read by managed services as `${output.<server>.<key>}`. |

```yaml
provisioning:
  - type: ansible
    role: attack_range_windows
    repository: https://github.com/splunk/attack_range
    revision: ar_v6
    rolePath: ansible_roles/attack_range_windows
    vars:
      attack_range_windows_password: $PASSWORD$
      attack_range_windows_splunk_ip: ${server.splunk.privateIp}
  - type: ansible
    role: attack_range_domain_join
    repository: https://github.com/splunk/attack_range
    revision: ar_v6
    rolePath: ansible_roles/attack_range_domain_join
    after:
      - win-dc
    collections:
      - ansible.windows
      - microsoft.ad
    vars:
      ar_domain_join_password: $PASSWORD$
      ar_domain_join_domain_controller_ip: 10.0.2.12
```

A `python` step names a script to run on the guest with `python3`, as `access.username`.

| Field | Required | Meaning |
|---|---|---|
| `source` | yes | `local` or `remote`. |
| `file` | when `source` is `local` | File name, including its extension. No path separator. |
| `url` | when `source` is `remote` | `https` URL of the script. |

> [!WARNING]
> `python` steps pass validation, but v6 doesn't run them yet. Use an Ansible role instead.

## Services

`services` declares what runs on the guest so the web console can show a link and the login for each service. Nothing is installed or configured from this list. The provisioning steps do that.

| Field | Required | Meaning |
|---|---|---|
| `name` | yes | Display name, unique within the server. |
| `scheme` | no | `http`, `https` (default), `ssh`, or `rdp`. |
| `port` | no | 1 to 65535. Defaults to the scheme's standard port: 80, 443, 22, or 3389. |
| `path` | no | URL path starting with `/`. Default `/`. |
| `address` | no | `auto` (default) uses the public address when the server has one, otherwise the private address. `public` or `private` picks one. |
| `host` | no | Host name the link uses instead of a server address, for example `${server.matomo.publicIp}.sslip.io`. May hold `${server...}`, `${service...}`, and `${output...}` [references](references.md). Overrides `address`. |
| `username` | no | Login shown next to the link. |
| `password` | no | Password shown, masked, next to the link. `$PASSWORD$` is replaced from the home config. |

The host is filled in after the build from the server's recorded addresses. Before that, the console shows the service without a link. `http` and `https` services become clickable links. `ssh` and `rdp` addresses are shown for copying. A private address works only while the range VPN is connected.

Changing only `services` in `update` does not run the provisioning steps again.

```yaml
services:
  - name: Splunk Web
    scheme: http
    port: 8000
    username: admin
    password: $PASSWORD$
  - name: Guacamole
    scheme: http
    port: 8080
    path: /guacamole
    username: admin
    password: $PASSWORD$
```

## Attachment

The server names a segment. It does not name a subnet id or a port group. Attack Range joins the server to the NetworkBinding with the same provider and location as the ServerBinding, then places each interface in the resource that binding emitted for the segment:

| Provider | Segment becomes | Interface is placed in |
|---|---|---|
| `aws` | subnet | that subnet |
| `azure` | subnet | that subnet |
| `gcp` | subnetwork | that subnetwork |
| `vmware` | port group | that port group |

The primary interface uses the default route of its segment. A further interface is attached to its segment and installs no default route.

## Addresses

Attack Range reserves the segment router and any NAT address on that segment. An interface address is a remaining host address in the segment CIDR.

- `auto` takes the next free host address on that segment.
- An explicit address falls inside the segment CIDR.
- An address is unique across every interface in the network.
- The router and the NAT addresses are unavailable.

In the bundled templates, `mgmt` (`10.0.2.0/24`) has router `10.0.2.1`. The address `10.0.2.10` is a valid primary address on that segment, and the default route follows `egress`.

## Example

The Windows server of `templates/aws/ar_aws_splunk_windows`:

```yaml
apiVersion: v0.1
kind: Server
metadata:
  name: win
spec:
  network: ar
  access:
    username: Administrator
    password: $PASSWORD$
    winrm:
      port: 5985
      scheme: http
      transport: basic
      certValidation: ignore
      timeoutSeconds: 1800
  bootstrap:
    userData: win.ps1
  provisioning:
    - type: ansible
      role: attack_range_windows
      repository: https://github.com/splunk/attack_range
      revision: ar_v6
      rolePath: ansible_roles/attack_range_windows
      vars:
        attack_range_windows_password: $PASSWORD$
        attack_range_windows_splunk_ip: 10.0.2.10
  services:
    - name: Remote Desktop
      scheme: rdp
      username: Administrator
      password: $PASSWORD$
  interfaces:
    - name: eth0
      segment: mgmt
      address: 10.0.2.11
```
