# vuln_iis_aspnet

A Windows **IIS + classic ASP.NET (.NET Framework)** web target for a detection / purple-team
range. It installs IIS and the classic ASP.NET 4.x pipeline and serves a small **benign** `.aspx`
page.

The purpose is to give the range a realistic classic-ASP.NET surface at a known state so the
sensors (Zeek, Splunk via `ludus_ar_windows`) and the range's own attacker tooling have something
to exercise and generate telemetry against. The scenario in mind is **NemesIIS (CVE-2026-142748)**,
which affects classic ASP.NET on the .NET Framework under IIS — ASP.NET Core is not in scope. The
served application is an ordinary page; the runtime/pipeline on the wire is the target, not any
app-level backdoor.

> **Isolation:** keep this host on the private range subnet, reachable only over the range VPN —
> never internet-exposed. The matching CVE has been exploited by a self-propagating worm, so an
> exposed unpatched host would be a real liability.

## What it does

1. **Freezes the patch level** (when `vuln_iis_disable_windows_update: true`): disables and stops the
   Windows Update service, sets the `NoAutoUpdate` policy, and blocks the `WaaSMedicSvc` / `UsoSvc`
   services that silently re-enable updates on Server 2022 — so the target surface is not
   auto-corrected over the life of a long-running range.
2. Installs IIS + classic ASP.NET (.NET Framework 4.x) features and management tools.
3. Deploys a benign `default.aspx` and makes it the default document.
4. Opens inbound HTTP and verifies the site answers.

## Variables

| Variable | Default | Notes |
|---|---|---|
| `vuln_iis_http_port` | `80` | Inbound HTTP port. |
| `vuln_iis_site_path` | `C:\inetpub\wwwroot` | Default site root. |
| `vuln_iis_default_doc` | `default.aspx` | The served page. |
| `vuln_iis_skip_windows_update` | `true` | Keeps the host at its as-shipped patch level (does not apply further updates during provisioning). |
| `vuln_iis_disable_windows_update` | `true` | Freezes the patch level for the life of the range: disables the Windows Update service + `NoAutoUpdate` policy and blocks `WaaSMedicSvc`/`UsoSvc`. Set `false` to let the node update normally. |

## Target fidelity (best-effort)

GCP's `windows-2022` images ship patched to a recent level, so this role **cannot guarantee** an
exactly-unpatched state for a brand-new CVE. It stands up the correct *surface* (IIS + classic
ASP.NET). To reach a specific pre-patch state you will likely need a base image or snapshot captured
at that patch level, or to remove the specific update on the host. Expect to tune this once you
test against it — that's the "best-effort exploitable" bargain.

Once you *have* reached the state you want, `vuln_iis_disable_windows_update` keeps it there:
Windows Update won't quietly re-patch the box between test runs. (The `NoAutoUpdate` policy and the
disabled `WaaSMedicSvc`/`UsoSvc` are the parts that actually make it stick on Server 2022 — merely
stopping `wuauserv` is not enough, as the orchestrator will restart it.)

## Telemetry

Pair this role with **`ludus_ar_windows`** on the same node for Sysmon + Splunk Universal Forwarder
(host + IIS logs), and set **`zeek_monitor: true`** on the host in the template so its traffic is
mirrored to the Zeek sensor.

## Example (template snippet)

```yaml
- name: iis
  image_family: "windows-2022"
  image_project: "windows-cloud"
  instance_type: "e2-standard-2"
  ip_last_octet: 12
  windows: true
  user_name: Administrator
  zeek_monitor: true
  roles:
    - role: P4T12ICK.ludus_ar_windows
      vars:
        ludus_ar_windows_password: changeme123!
        ludus_ar_windows_splunk_ip: 10.0.2.10
    - role: vuln_iis_aspnet
    - role: P4T12ICK.ar_domain_join
      vars:
        ar_domain_join_password: changeme123!
        ar_domain_join_domain_controller_ip: 10.0.2.11
```
