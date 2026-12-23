# VECTR Template — Smoke Test

Validates the `templates/gcp/vectr_gcp.yml` range: VECTR Community Edition **9.14.0**
plus a Splunk server and a Windows client. Range id: `2ea94b39-b9ec-49f1-abbb-fa1710245b3d`.

Goal: confirm VECTR is healthy, the core purple-team workflow works, and the API/data
hook (GraphQL) is reachable — the pieces we care about for centralizing telemetry / RLVR
data. Work top to bottom; stop and note anything that fails.

## 0. Preconditions

- [ ] WireGuard tunnel to the range is **up** on the Mac (`vectr-range`).
- [ ] Mac `/etc/hosts` contains: `10.0.2.20  vectr.range.local`
- [ ] Build status is `running` (I confirmed all four hosts reachable over the VPN).

### Access reference

| Host | Address | Credentials |
|---|---|---|
| VECTR UI | `https://vectr.range.local:8081` | `admin` / *(password you just changed)* |
| VECTR GraphQL | `https://vectr.range.local:8081/sra-purpletools-rest/graphql` | API key: `Authorization: VEC1 <keyId>:<secret>` |
| Splunk web | `https://10.0.2.10:8000` | `admin` / `changeme123!` |
| Windows client | RDP `10.0.2.11:3389` | `Administrator` / `changeme123!` |

> Self-signed certs throughout — expect browser warnings; `curl` uses `-k`.
> All commands below run **from the Mac terminal** (it's on the VPN).

---

## 1. Access & health

- [ ] **1.1** Open `https://vectr.range.local:8081` → VECTR login page renders (no TLS handshake error).
- [ ] **1.2** Log in with `admin` + the new password → lands on the VECTR dashboard.
- [ ] **1.3** Old default password `11_ThisIsTheFirstPassword_11` is **rejected** (confirms the change stuck).
- [ ] **1.4** Footer / About shows version **9.14.0**.

Quick CLI health check (no login):
```bash
curl -sk -o /dev/null -w "webui=%{http_code}\n" https://vectr.range.local:8081/sra-purpletools-webui/app/
# expect: webui=200
```

---

## 2. Core purple-team workflow

This is the heart of VECTR — proving it can hold assessment data.

- [ ] **2.1** Create a **Database** (e.g. `smoke-test`) — *Databases → New*, or use the default.
- [ ] **2.2** Create an **Assessment** inside it (e.g. `SAR Smoke Test`).
- [ ] **2.3** Create a **Campaign** under the assessment (e.g. `Baseline`).
- [ ] **2.4** Add a **Test Case** — pick a MITRE ATT&CK technique (e.g. *T1059.001 PowerShell*).
- [ ] **2.5** Set an **outcome** on the test case (Blocked / Detected / Not Detected) and save.
- [ ] **2.6** Open the **Heat Map / reporting view** → the recorded outcome shows up.

Pass = the test case persists across a page reload and appears in the heat map.

---

## 3. Data import (templates / telemetry in)

- [ ] **3.1** Import a built-in **MITRE ATT&CK template** (*Import → Template Library*, or the
      ATT&CK Navigator import) → test cases populate without error.
- [ ] **3.2** Export the assessment (*Export → JSON/CSV*) → file downloads and opens.

Confirms VECTR can both ingest a technique catalogue and emit data for downstream use.

---

## 4. API / data hook (GraphQL) — the RLVR export path

- [ ] **4.1** In the UI, create an **API key**: *User menu → API Keys → New*. Copy the
      `keyId` and `secret` (shown once).
- [ ] **4.2** Connectivity (unauth) — endpoint is alive and wants POST:
```bash
curl -sk -o /dev/null -w "graphql=%{http_code}\n" https://vectr.range.local:8081/sra-purpletools-rest/graphql
# expect: graphql=405  (GET not allowed — the endpoint exists)
```
- [ ] **4.3** Authenticated introspection — the key works end to end:
```bash
KEYID=<keyId>; SECRET=<secret>
curl -sk https://vectr.range.local:8081/sra-purpletools-rest/graphql \
  -H "Authorization: VEC1 $KEYID:$SECRET" \
  -H "Content-Type: application/json" \
  -d '{"query":"{ __schema { queryType { name } } }"}'
# expect: JSON with data.__schema.queryType.name (not an auth error)
```
- [ ] **4.4** Pull real data — query the assessment created in section 2 (explore the schema
      in VECTR's GraphiQL console if present, or via introspection) and confirm the test-case
      outcome comes back over the API.

Pass = an API key can read assessment data out of VECTR programmatically. This is the hook
we'd use to feed detection outcomes into an RLVR pipeline.

---

## 5. Supporting range (light checks)

- [ ] **5.1** Splunk web `https://10.0.2.10:8000` loads; log in `admin` / `changeme123!`.
- [ ] **5.2** Splunk is indexing the Windows host — search `index=* host=ar-win* | head 10`
      returns events (confirms the forwarder path works).
- [ ] **5.3** RDP to the Windows client `10.0.2.11` with `Administrator` / `changeme123!`.

---

## 6. Stretch — end-to-end detection loop (optional, next session)

The real validation of "centralize telemetry": run a technique, see it in Splunk, record the
outcome in VECTR.

- [ ] **6.1** RDP to Windows, run a benign technique (e.g. `whoami /priv`, or an Atomic Red
      Team test for T1059.001).
- [ ] **6.2** In Splunk, search for the resulting event (`index=* host=ar-win* EventCode=4688`
      or the relevant sourcetype).
- [ ] **6.3** In VECTR, set the matching test case's outcome based on whether Splunk caught it.

> Note: Splunk **HEC (8088) is not open** on this build — Windows logs reach Splunk via the
> SAR universal forwarder, not HEC. If a later test needs HEC (e.g. pushing data straight into
> Splunk), we'll enable it in the Splunk role.

---

## Teardown

Leave the range **up** for now. When done:
```bash
curl -s -X POST http://localhost:4000/attack-range/destroy \
  -H "Content-Type: application/json" \
  -d '{"attack_range_id":"2ea94b39-b9ec-49f1-abbb-fa1710245b3d"}'
```

## What a pass means

Sections 1–4 green = the VECTR template is validated: VECTR stands up correctly, the purple-team
data model works, and the GraphQL API is usable as a data hook. Section 6 is the end-to-end goal
and can wait for a dedicated session.
