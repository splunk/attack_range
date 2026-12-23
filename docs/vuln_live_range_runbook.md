# Live-Testing Range — Runbook

Operating guide for the `templates/gcp/vuln_live_gcp.yml` range: a 10-node detection /
purple-team lab with Active Directory + ADCS, two deliberately vulnerable targets (IIS and
PHP), a Zeek sensor, Splunk, Kali/ARTEX, ACE, and VECTR. Reference range id (first build):
`ae72e9e1-3fb2-4d59-82fa-4cbbfef87dac`.

Goal: stand the range up reproducibly, confirm the telemetry path works end to end, and keep the
vulnerable targets frozen at their chosen patch level. Work top to bottom; stop and note anything
that fails.

---

## 0. Architecture

Private subnet `10.0.2.0/24`, reachable only over the range WireGuard VPN.

| Node | IP | Role(s) | Purpose |
|---|---|---|---|
| `splunk` | `.10` | `ludus_ar_splunk`, `ar_guacamole` | Telemetry sink + browser RDP/SSH gateway |
| `dc` | `.11` | `windows_freeze_updates`, `ludus_ar_windows`, `ar_domain_controller`, `ad_certificate_services` | AD-DS + DNS + Enterprise Root CA (ESC1 template) |
| `iis` | `.12` | `ludus_ar_windows`, `vuln_iis_aspnet`, `ar_domain_join` | Vulnerable IIS / classic ASP.NET (NemesIIS surface) |
| `win` | `.13` | `windows_freeze_updates`, `ludus_ar_windows`, `ar_domain_join` | Domain-joined client |
| `php` | `.14` | `vuln_php` | Vulnerable PHP/Apache (PHP2Shell surface) |
| `zeek` | `.15` | `ludus_ar_zeek` | Passive network sensor (packet mirror) |
| `kali` | `.16` | `kali_bootstrap`, `ar_kali` | Attacker host |
| `artex` | `.17` | `artex_server` | ARTEX agent console |
| `ace` | `.18` | `ace_server` | Adversary Chain Engine |
| `vectr` | `.19` | `vectr_server` | Purple-team tracking |

`iis`, `win`, and `php` carry `zeek_monitor: true`, so their traffic is mirrored to the Zeek
sensor. The targets are **benign pages** — the vulnerability is in the pinned runtime / patch
state, for authorized detection testing only.

---

## 1. Build

Two-phase VPN build driven through the SAR Docker API at `localhost:4000`.

- [ ] **Credentials.** `~/SAR/check-gcp-creds.sh` exits `0` (ADC impersonates `cyber-range-sa`).
- [ ] **Quota.** `us-east1` `SSD_TOTAL_GB` ≥ ~650 (the range needs ~620 GB; raised to **1000**).
      Check for lingering ranges first — a "destroyed" range can keep running and hold quota:
      `gcloud compute instances list --project cyberrange-37729`.
- [ ] **Roles present.** The three local roles are baked into the API image, not bind-mounted —
      after any edit, `docker cp` them in: `vuln_php`, `vuln_iis_aspnet`, `ad_certificate_services`,
      `windows_freeze_updates`.

```bash
# Phase 1 — infra + WireGuard (ends at wait_for_vpn)
curl -s -X POST localhost:4000/attack-range/build \
  -H 'Content-Type: application/json' -d '{"template":"gcp/vuln_live_gcp.yml"}'

# Save the tunnel config from status, import + activate it in the WireGuard app on the Mac:
curl -s localhost:4000/attack-range/status/<id> | python3 -c \
  'import json,sys;open("vuln-live.conf","w").write(json.load(sys.stdin)["wireguard_config"])'

# Phase 2 — the lab build (ends at running); ~60-75 min for all 10 nodes
curl -s -X POST localhost:4000/attack-range/build \
  -H 'Content-Type: application/json' -d '{"attack_range_id":"<id>"}'
```

> Status semantics: a terminal failure shows `status` = the phase name (`build_lab`) with `error`
> set, **not** a literal "failed". Watch `end_time`, not a status string. The lab build is long —
> Kali conversion and the ARTEX/ACE/VECTR Docker builds are the slow tail.

---

## 2. Access reference

All over the VPN. Self-signed certs throughout (`curl -k`, browser warnings expected).

| Service | Address | Credentials |
|---|---|---|
| Splunk web | `http://10.0.2.10:8000` | `admin` / `changeme123!` |
| Guacamole | `http://10.0.2.10:8080/guacamole/` | browser RDP/SSH/VNC to every node |
| DC (AD/ADCS/DNS) | RDP `10.0.2.11:3389` | `Administrator` / `changeme123!` |
| IIS target | `http://10.0.2.12` | NemesIIS surface |
| Win client | RDP `10.0.2.13:3389` | `Administrator` / `changeme123!` (domain-joined) |
| PHP target | `http://10.0.2.14` | PHP2Shell surface |
| Zeek | SSH `10.0.2.15` | sensor (passive) |
| Kali | SSH `10.0.2.16` | pw `s3cr3t!` |
| ARTEX | `http://10.0.2.17:8787` | console |
| ACE | `http://10.0.2.18:5173` | frontend (Postgres `:5432` internal-only) |
| VECTR | `https://vectr.range.local:8081` | add `10.0.2.19 vectr.range.local` to the Mac hosts file |

---

## 3. Health check

From the Mac (or the API container, which is on the VPN):

- [ ] All 10 nodes answer on their service ports (SSH/RDP/HTTP as above).
- [ ] Vulnerable targets serve the right surface:

```bash
curl -sD - http://10.0.2.14/ -o /dev/null | grep -i 'Server\|X-Powered-By'   # Apache + PHP/8.4.26
curl -sD - http://10.0.2.12/ -o /dev/null | grep -i 'Server\|X-Powered-By'   # Microsoft-IIS/10.0 + ASP.NET
```

Expected: `php` reports `Apache/2.4.x` + `PHP/8.4.26` (below the 8.4.27 fix); `iis` reports
`Microsoft-IIS/10.0` + `ASP.NET`.

---

## 4. Telemetry smoke test

Confirms the detection path: target traffic → Zeek + Windows host logs → Splunk.

1. **Generate benign activity** against the two web targets with a unique marker:

```bash
TS=$(date +%s)
for i in $(seq 1 12); do
  curl -s -o /dev/null -A SAR-SMOKETEST "http://10.0.2.14/?probe=SMOKETEST_${TS}&n=$i"
  curl -s -o /dev/null -A SAR-SMOKETEST "http://10.0.2.12/?probe=SMOKETEST_${TS}&n=$i"
done
echo "marker=SMOKETEST_${TS}"
```

2. **Confirm Zeek captured it** (Splunk `zeek` index) — run via the REST API, `admin:changeme123!`:

```bash
curl -sku admin:changeme123! https://10.0.2.10:8089/services/search/jobs/export \
  --data-urlencode 'search=search index=zeek sourcetype="bro:http:json" SMOKETEST
    | stats count values(uri) by id.resp_h user_agent' \
  -d output_mode=csv -d earliest_time=-20m
```

Expected: **12 events for `10.0.2.12` and 12 for `10.0.2.14`**, UA `SAR-SMOKETEST`, with the full
`?probe=SMOKETEST_<ts>` URIs. (Reference run: 24/24 captured.)

3. **Confirm Windows host telemetry** (`win` index): all three Windows nodes forward
   `XmlWinEventLog` (Sysmon + Windows events), including Sysmon EID 3 (network connect):

```bash
curl -sku admin:changeme123! https://10.0.2.10:8089/services/search/jobs/export \
  --data-urlencode 'search=search index=win earliest=-20m | stats count by host' \
  -d output_mode=csv
```

> Note: on a quick HTTP hit, **Zeek logs all 12 connections while host Sysmon may log only 1** —
> that gap is exactly why the Zeek sensor is on the monitored targets. Network + host together give
> the coverage; neither alone does.

---

## 5. Keeping targets vulnerable (patch freeze)

Windows auto-update will quietly re-patch a target and erase the surface you're testing. The
`windows_freeze_updates` role prevents that and is applied to **all** Windows nodes (`dc`, `iis`,
`win`). On Server 2022, stopping `wuauserv` alone is not enough — `UsoSvc` and `WaaSMedicSvc`
restart it — so the role also sets the `NoAutoUpdate` policy and disables those two services.

Verify on any Windows node:

```bash
# from the API container, against the generated inventory
ansible -i /app/terraform/ansible/inventory.yaml dc:iis:win -m ansible.windows.win_shell \
  -a 'Get-Service wuauserv | Select Status,StartType | ConvertTo-Json -Compress'
```

Expected: `wuauserv` = `Stopped` / `Disabled`, policy `NoAutoUpdate=1`. The `php` target needs no
freeze — its version is pinned in the Docker image (`php:8.4.26-apache`), unaffected by OS updates.

### Target fidelity caveats

- **IIS (NemesIIS):** GCP's `windows-2022` image ships already-patched, so the *surface* (classic
  ASP.NET on IIS 10) is correct but the specific CVE may not be live-exploitable. The freeze keeps
  the state fixed; reaching a truly unpatched state needs a patch rollback or a base-image snapshot.
- **ADCS (ESC1):** the `RangeESC1` template is best-effort. If `certutil -CATemplates` doesn't list
  it on the CA, finish it manually (see the `ad_certificate_services` README). It's a cert-template
  misconfiguration, not a patch-level issue — the freeze doesn't affect it.
- **PHP (PHP2Shell):** genuinely under-patched at the runtime level (8.4.26 < 8.4.27 fix), on
  mod_php/Apache — the highest-risk configuration.

---

## 6. Teardown

```bash
curl -s -X POST localhost:4000/attack-range/destroy \
  -H 'Content-Type: application/json' -d '{"attack_range_id":"<id>"}'
```

Then **verify** it actually went (the destroy can report `error` yet still finish, and a lingering
range holds SSD quota + billing):

```bash
gcloud compute instances list --project cyberrange-37729     # should be empty for this range
gcloud compute regions describe us-east1 --project cyberrange-37729 --format=json \
  | python3 -c 'import json,sys;[print(q["metric"],q["usage"],"/",q["limit"]) for q in json.load(sys.stdin)["quotas"] if q["metric"]=="SSD_TOTAL_GB"]'
```
