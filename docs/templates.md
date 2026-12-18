[Docs](README.md)

# Templates

A template is a folder of YAML documents that describes a lab. This page lists the templates that ship with Attack Range and shows how to write your own. The [template reference](reference/README.md) lists every field.

## Bundled templates

The templates live in [`templates/<provider>/<name>`](../templates). The web console and the API name them `provider/name`.

All bundled templates use the network `10.0.0.0/16`. The internet-facing segment `public` (`10.0.1.0/24`) holds the WireGuard gateway and NAT. The servers sit on the private segment `mgmt` (`10.0.2.0/24`), which reaches the internet through NAT. The perimeter is `0.0.0.0/0`. Narrow it with `--set` or in the build form (see [The perimeter](networking.md#the-perimeter)).

### AWS (region `eu-west-2`)

| Template | Servers | What it is for |
|---|---|---|
| [`aws/ar_aws_splunk_minimal`](../templates/aws/ar_aws_splunk_minimal) | `splunk` (Ubuntu 22.04, t3.xlarge) | Just a Splunk server with the Attack Range apps and add-ons |
| [`aws/ar_aws_splunk_enterprise_security`](../templates/aws/ar_aws_splunk_enterprise_security) | `splunk` (Ubuntu 22.04, t3.2xlarge) | The minimal Splunk server plus Splunk Enterprise Security. Needs the ES package in `apps/` (see below). |
| [`aws/ar_aws_splunk_windows`](../templates/aws/ar_aws_splunk_windows) | `splunk`, `win` (Windows Server 2022) | Splunk plus a Windows server with Sysmon and the Universal Forwarder. Guacamole on the Splunk server gives browser RDP to `win`. |
| [`aws/ar_aws_splunk_windows_domain`](../templates/aws/ar_aws_splunk_windows_domain) | `splunk`, `win-dc`, `win` | Active Directory: `win-dc` is a domain controller and `win` joins the domain |
| [`aws/ar_aws_dfir_lab_apache_active_mq`](../templates/aws/ar_aws_dfir_lab_apache_active_mq) | `splunk`, `dc`, `activemq`, `backup`, `kali` | Incident-response lab: a domain with an ActiveMQ 5.18.2 server vulnerable to CVE-2023-46604, a Veeam backup server, and Kali |
| [`aws/ar_aws_dfir_lab_crushftp_inc`](../templates/aws/ar_aws_dfir_lab_crushftp_inc) | `splunk`, `dc`, `crushftp`, `fileserver`, `backup`, `workstation`, `kali` | Incident-response lab after the DFIR Report's CrushFTP and INC ransomware case: a domain with a CrushFTP 11 server, a file share of user documents, a Veeam backup server, a workstation with Chrome, and Kali. Vulnerable to CVE-2025-54309 only with an old CrushFTP build in `apps/CrushFTP11.zip` (see below). |
| [`aws/ar_aws_dfir_lab_bengal_seo`](../templates/aws/ar_aws_dfir_lab_bengal_seo) | `splunk`, `win`, `matomo`, `kali`, and a `website` managed service | A static website on AWS Amplify, tracked by a public Matomo server, plus Windows and Kali. Shows [managed services and outputs](reference/managed-service.md). |

### Azure (region `westeurope`)

| Template | Servers | What it is for |
|---|---|---|
| [`azure/ar_azure_splunk_minimal`](../templates/azure/ar_azure_splunk_minimal) | `splunk` (Ubuntu 22.04, Standard_D4s_v3) | Just a Splunk server with the Attack Range apps and add-ons |
| [`azure/ar_azure_splunk_enterprise_security`](../templates/azure/ar_azure_splunk_enterprise_security) | `splunk` (Ubuntu 22.04, Standard_D8s_v3) | The minimal Splunk server plus Splunk Enterprise Security. Needs the ES package in `apps/` (see below). |
| [`azure/ar_azure_splunk_windows`](../templates/azure/ar_azure_splunk_windows) | `splunk`, `win` (Windows Server 2022) | Splunk plus a Windows server with Sysmon and the Universal Forwarder. Guacamole on the Splunk server gives browser RDP to `win`. |
| [`azure/ar_azure_splunk_windows_domain`](../templates/azure/ar_azure_splunk_windows_domain) | `splunk`, `win-dc`, `win` | Active Directory: `win-dc` is a domain controller and `win` joins the domain |
| [`azure/ar_azure_dfir_lab_apache_active_mq`](../templates/azure/ar_azure_dfir_lab_apache_active_mq) | `splunk`, `dc`, `activemq`, `backup`, `kali` | Incident-response lab: a domain with an ActiveMQ 5.18.2 server vulnerable to CVE-2023-46604, a Veeam backup server, and Kali |
| [`azure/ar_azure_dfir_lab_bengal_seo`](../templates/azure/ar_azure_dfir_lab_bengal_seo) | `splunk`, `win`, `matomo`, `kali`, and a `website` managed service | A static website on an Azure Storage account, tracked by a public Matomo server, plus Windows and Kali |
| [`azure/ar_azure_cisco_lab`](../templates/azure/ar_azure_cisco_lab) | `splunk`, `fmc`, `ftd`, `win` | Cisco Secure Firewall: a Management Center (FMCv) and a Threat Defense (FTDv) between an outside and an inside segment, with their events sent to Splunk over syslog |

Templates with a Kali server need a one-time subscription to **Kali Linux** in the AWS Marketplace. On Azure, accept the Kali image terms once per subscription:

```bash
az vm image terms accept --publisher kali-linux --offer kali --plan kali-2026-2
```

On Azure, the Windows admin account is `AzureAdmin`, because Azure does not allow `Administrator`. Use it for RDP and the domain logins.

The CrushFTP lab installs the current CrushFTP 11 build unless `apps/CrushFTP11.zip` holds another. CrushFTP's site offers only the patched build, so to reproduce CVE-2025-54309, supply a build older than 11.3.4_23 yourself. CrushFTP stays on the private segment: Kali, inside the range, plays the internet attacker.

The Cisco lab needs FMCv and FTDv images in your subscription. Upload them with [`upload azure`](images.md), then build with:

```bash
attack-range build azure/ar_azure_cisco_lab \
  --set 'fmc-azure.spec.azure.imageId=<FMC image id>' \
  --set 'ftd-azure.spec.azure.imageId=<FTD image id>'
```

### GCP (region `europe-west2`)

| Template | Servers | What it is for |
|---|---|---|
| [`gcp/ar_gcp_splunk_minimal`](../templates/gcp/ar_gcp_splunk_minimal) | `splunk` (Ubuntu 22.04, e2-standard-4) | Just a Splunk server with the Attack Range apps and add-ons |
| [`gcp/ar_gcp_splunk_enterprise_security`](../templates/gcp/ar_gcp_splunk_enterprise_security) | `splunk` (Ubuntu 22.04, e2-standard-8) | The minimal Splunk server plus Splunk Enterprise Security. Needs the ES package in `apps/` (see below). |
| [`gcp/ar_gcp_splunk_windows`](../templates/gcp/ar_gcp_splunk_windows) | `splunk`, `win` (Windows Server 2022) | Splunk plus a Windows server with Sysmon and the Universal Forwarder. Guacamole on the Splunk server gives browser RDP to `win`. |
| [`gcp/ar_gcp_splunk_windows_domain`](../templates/gcp/ar_gcp_splunk_windows_domain) | `splunk`, `win-dc`, `win` | Active Directory: `win-dc` is a domain controller and `win` joins the domain |
| [`gcp/ar_gcp_dfir_lab_apache_active_mq`](../templates/gcp/ar_gcp_dfir_lab_apache_active_mq) | `splunk`, `dc`, `activemq`, `backup`, `kali` | Incident-response lab: a domain with an ActiveMQ 5.18.2 server vulnerable to CVE-2023-46604, a Veeam backup server, and Kali |
| [`gcp/ar_gcp_dfir_lab_bengal_seo`](../templates/gcp/ar_gcp_dfir_lab_bengal_seo) | `splunk`, `win`, `matomo`, `kali`, and a `website` managed service | A static website in a public Cloud Storage bucket, tracked by a public Matomo server, plus Windows and Kali |

The GCP templates mirror the AWS ones. Set the project with `gcp.project` in the NetworkBinding, or leave it to `GOOGLE_CLOUD_PROJECT` or `gcloud config` (see [Getting started](getting-started.md#what-you-need)).

On GCP, the Windows admin account is `Administrator`, as on AWS. GCP images ship with it turned off, so the bootstrap script `win.gcp.ps1` turns it on with your password.

GCP has no public Kali image. The `kali` server boots Debian 12, and its startup script `kali.gcp.sh` converts it to Kali Rolling with `kali-linux-headless`. That takes about 20 minutes after the instance starts.

The website in `ar_gcp_dfir_lab_bengal_seo` is a bucket anyone can read. A project or organization that enforces public access prevention blocks it.

### What the servers get

- **Splunk** is installed by [`ansible-role-for-splunk`](https://github.com/splunk/ansible-role-for-splunk). A second step of the same role deploys apps from the `attack-range-appbinaries` S3 bucket: the Attack Range add-on, the Windows, Sysmon, and Unix add-ons, CIM, ES Content Update, and Cisco Security Cloud. Log in to Splunk Web at `http://10.0.2.10:8000` as `admin` with your password.
- **Windows servers** run `attack_range_windows`. It turns off Defender, enables PowerShell and command-line logging, installs Sysmon, the Universal Forwarder, and Atomic Red Team, and forwards the logs to Splunk.
- **Enterprise Security** is installed by `attack_range_enterprise_security` in `ar_aws_splunk_enterprise_security`, `ar_azure_splunk_enterprise_security`, and `ar_gcp_splunk_enterprise_security`. ES is licensed, so it is not in the S3 bucket: download the package from Splunkbase into the `apps/` folder of your checkout (for example `apps/splunk-enterprise-security_851.spl`) before you build. Docker Compose mounts that folder at `/app/apps`. The role uploads the package, installs it, and runs `essinstall`, which takes 15 to 20 minutes. It also turns on HTTPS, so Splunk Web is at `https://10.0.2.10:8000`.
- **Guacamole** (`http://10.0.2.10:8080/guacamole`) offers RDP to the Windows servers in the browser. Log in as `admin` with your password.

See [Ansible roles](ansible-roles.md) for each role's variables.

## Writing a template

Ranges are only built from templates, so save your own as a template first. Start by copying a bundled template into the templates folder of your home, `~/.attack_range/templates/` (or `$ATTACK_RANGE_HOME/templates/`):

```bash
cp -r templates/aws/ar_aws_splunk_windows ~/.attack_range/templates/my-lab
attack-range build my-lab
```

The folder name is the template name: 1 to 63 lowercase letters, digits, or hyphens. You can also save a template with **New template** in the web console or with `POST /templates`.

> [!TIP]
> An AI coding agent can write the template for you, from a description or a threat report. The repository ships the agent instructions, an Ansible Galaxy MCP server, and Ansible skills for it. See [AI-assisted template development](ai-assisted-templates.md).

### Folder layout

```text
my-lab/
├── template.yaml                         # display name, description, id, date
├── ar.network.yaml                       # Network
├── ar.network-binding.aws.yaml           # NetworkBinding for AWS
├── ar.network-binding.azure.yaml         # NetworkBinding for Azure (optional)
├── ar.network-binding.gcp.yaml           # NetworkBinding for GCP (optional)
├── splunk.server.yaml                    # Server
├── splunk.server-binding.aws.yaml        # ServerBinding for AWS
├── win.server.yaml
├── win.server-binding.aws.yaml
├── user-data/                            # bootstrap files the servers name
│   └── app.ps1
└── content/                              # files of managed services
    └── website/
```

Attack Range reads every `*.yaml` and `*.yml` file in the folder, except `template.yaml`. File names don't matter, but `<name>.<kind>.<provider>.yaml` keeps a template readable. You can also put all documents into one file, separated by `---`.

### template.yaml

`template.yaml` describes the template. It isn't a range document, and it's optional. The web console shows its name as the template's title, and its description, id, and date on the template cards and the template page:

```yaml
name: Splunk and Windows                   # display name
description: Splunk plus a Windows Server 2022 host with Sysmon and the Universal Forwarder.
references:                                # optional links, shown on the template page
  - https://example.com/report-the-lab-is-based-on/
id: b747bc30-dd36-4a0a-a9cb-e082bcfc394a   # a UUID, unique across templates
date: 2026-12-16                           # when the template was created
```

`references` is optional: a list of `http` or `https` links, such as the DFIR Report case a DFIR lab rebuilds. The web console shows them on the template card and in a References list on the template page. No other keys are allowed. A template saved in the web console or with `POST /templates` gets a `template.yaml` with a new id and today's date. Its name, description, and references come from the request's `title`, `description`, and `references`, or from a `template.yaml` among the uploaded files. A copy made with **Copy to new template** keeps the references. Every bundled template has a `template.yaml`, and each DFIR lab links its DFIR Report case.

Each server needs one `ServerBinding` for the provider you build on. A template you build from must bind exactly one provider, so keep one template per provider, as the bundled templates do.

### A minimal template

This template creates one Ubuntu server on a private segment, reached through the VPN:

```yaml
apiVersion: v0.1
kind: Network
metadata:
  name: lab
spec:
  addressSpace:
    cidr: 10.0.0.0/16
  zones:
    - name: edge
      exposure: internet
    - name: private
      exposure: private
  segments:
    - name: public
      zone: edge
      cidr: 10.0.1.0/24
    - name: mgmt
      zone: private
      cidr: 10.0.2.0/24
      filters: [internal]
  gateways:
    - name: internet
      type: internet
      attach: public
    - name: egress
      type: nat
      attach: public
      serves: [mgmt]
  reachability:
    - from: mgmt
      to: internet
      via: egress
  filters:
    - name: internal          # the VPN gateway reaches the servers from inside the VPC
      rules:
        - direction: ingress
          protocol: any
          sources: [10.0.0.0/16]
        - direction: egress
          protocol: any
          destinations: [0.0.0.0/0]
---
apiVersion: v0.1
kind: NetworkBinding
metadata:
  name: lab-aws
spec:
  network: lab
  provider: aws
  location: eu-west-2
  realize:
    network: vpc
    segment: subnet
    internet: internet-gateway
    nat: nat-gateway
    filter: security-group
---
apiVersion: v0.1
kind: Server
metadata:
  name: linux
spec:
  network: lab
  access:
    username: ubuntu          # connects with the range's SSH key
  interfaces:
    - name: eth0
      segment: mgmt
      address: 10.0.2.20
  services:
    - name: SSH
      scheme: ssh
      username: ubuntu
---
apiVersion: v0.1
kind: ServerBinding
metadata:
  name: linux-aws
spec:
  server: linux
  provider: aws
  location: eu-west-2
  realize:
    server: instance
    interface: network-interface
  aws:
    instanceType: t3.medium
    ami_name_filter: ubuntu/images/hvm-ssd/ubuntu-jammy-22.04-amd64-server-*
    ami_owner: "099720109477"
    rootVolume:
      sizeGiB: 30
      type: gp3
```

Add `provisioning` steps to the server to install software. See [Provisioning](provisioning.md).

### Things to get right

- **Let the VPN gateway in.** Ansible connects from the WireGuard gateway, which sits inside the address space. A segment with filters needs a rule that admits the address space, like `internal` above. A segment without filters gets a default group that allows no inbound traffic.
- **Private segments need NAT to install software.** Without a `nat` gateway and a `reachability` entry, servers on a private segment can't download packages.
- **Pick addresses outside the reserved ones.** The first host address of each segment is its router, and a NAT gateway takes the next one on its segment. `auto` picks a free address for you. Fixed addresses are easier to use in role variables, such as the Splunk address that Windows forwards to.
- **Windows servers use WinRM.** Set `access.password: $PASSWORD$` and `access.winrm`, and add a bootstrap script that enables WinRM. The bundled `win.ps1` does that. See [Bootstrap](reference/server.md#bootstrap).

### Placeholders

| Token | Replaced with |
|---|---|
| `$USER$` | Your user name from `config.yaml` |
| `$PASSWORD$` | Your password from `config.yaml` |
| `${server.<name>.privateIp}`, `${server.<name>.publicIp}` | A server's address, known after Terraform ran |
| `${service.<name>.<attribute>}` | An attribute of a managed service, such as its URL |
| `${output.<server>.<key>}` | A value a server's role published |

`$USER$` and `$PASSWORD$` work in any document and bootstrap file. The `${...}` references work only in certain fields. See [References](reference/references.md).

### Saving a template

Templates you save in the web console, or with `POST /templates`, are stored in `~/.attack_range/templates/<name>/` and can be built by name. Templates in the repository's `templates/<provider>/` folder appear automatically as `provider/name`.

### Keeping local values out of git

Some fields hold values that only make sense in your account, such as the Azure image ids in the Cisco lab. `commit-replacements.yaml` lists such fields together with a neutral value. The pre-commit hook in `hooks/` writes the neutral value into the staged file and leaves your working copy alone. Enable the hook once:

```bash
git config core.hooksPath hooks
```
