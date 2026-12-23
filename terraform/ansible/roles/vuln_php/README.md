# vuln_php

A Linux web target for a detection / purple-team range. It runs **Apache + mod_php at a pinned
PHP runtime version** (via the official `php:<tag>-apache` Docker image) serving a small **benign**
PHP info page.

The purpose is to give the range a realistic PHP service at a known version so the sensors
(Zeek network capture, Splunk) and the range's own attacker tooling (Kali / ARTEX) have something
to exercise and generate telemetry against. The served application is an ordinary page — the
version on the wire is the target surface, not any app-level backdoor.

> **Isolation:** keep this host on the private range subnet, reachable only over the range VPN.
> Never expose it to the internet.

## What it does

1. Installs Docker (same approach as the other container roles).
2. Pulls a **pinned** `php:<tag>` image and runs it on `vuln_php_http_port` (default 80), serving
   `index.php`.
3. Waits for the HTTP listener and prints the exact PHP version actually running.

## Variables

| Variable | Default | Notes |
|---|---|---|
| `vuln_php_image_tag` | `8.4.26-apache` | Official `php` Docker tag. Pick a tag in the affected line for the scenario under test. Docker Hub keeps old tags, so this pins the runtime exactly. |
| `vuln_php_http_port` | `80` | Published HTTP port. |
| `vuln_php_dir` | `/opt/vuln_php` | App + container location on the VM. |
| `vuln_php_splunk_ip` | `""` | Reserved for host-log forwarding (see below). |

**PHP2Shell scenario (CVE-2026-109618 / CVE-2026-109619):** fixed in PHP 8.5.12 / 8.4.27 / 8.3.36 /
8.2.35. Pin `vuln_php_image_tag` to a tag *below* the fix for the line you want (e.g. `8.4.26-apache`).
Before a build, confirm the tag is published:

```bash
docker manifest inspect php:8.4.26-apache >/dev/null && echo exists
```

If a specific tag isn't on Docker Hub, pick the nearest earlier published tag in the same line.
"Best-effort exploitable": the runtime version is pinned, but whether a given technique fires can
depend on SAPI/build specifics — expect to tune the tag once you test against it.

## Telemetry

v1 relies on **Zeek** for this node's telemetry — set `zeek_monitor: true` on the host in the
template so its traffic is mirrored to the Zeek sensor. Host-level log forwarding (Apache
access/error + PHP logs into Splunk via a Universal Forwarder) is a planned add-on; `vuln_php_splunk_ip`
is the hook for it.

## Example (template snippet)

```yaml
- name: php
  image_family: "ubuntu-2204-lts"
  image_project: "ubuntu-os-cloud"
  instance_type: "e2-standard-2"
  ip_last_octet: 14
  linux: true
  user_name: ubuntu
  zeek_monitor: true
  roles:
    - role: vuln_php
      vars:
        vuln_php_image_tag: "8.4.26-apache"
```
