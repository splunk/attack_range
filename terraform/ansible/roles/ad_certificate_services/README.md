# ad_certificate_services

Adds **AD Certificate Services** (an Enterprise Root CA) to the domain controller, plus a
**best-effort ESC1-style certificate template**, for cert-abuse **detection / purple-team testing**
in an isolated range.

ESC1 is a well-known certificate-template misconfiguration (enrollee supplies the subject + a
client-authentication EKU + low-privileged enrollment + no manager approval). Standing it up in a
lab lets you generate the corresponding telemetry and validate detections — the same reason the
rest of this range exists.

> **Isolation:** run this only on a range DC that lives on the private subnet behind the VPN. A
> weak cert template is for detection testing in a closed lab, not anything reachable from outside.

## Order

Run **after** `P4T12ICK.ar_domain_controller` on the **same (DC) node** — it needs the promoted
domain and enterprise-admin context.

## What it does

1. Installs the AD CS Certification Authority role.
2. Configures an **Enterprise Root CA** (idempotent — skips if one is already configured).
3. Best-effort: clones a built-in template, flips `ENROLLEE_SUPPLIES_SUBJECT`, ensures a
   client-auth EKU, removes manager approval, grants **Enroll/AutoEnroll** to `Domain Users`, and
   publishes it to the CA. **Non-fatal** — the CA still stands if this needs manual finishing.

## Variables

| Variable | Default | Notes |
|---|---|---|
| `ad_cs_ca_common_name` | `range-Root-CA` | CA common name. |
| `ad_cs_template_name` | `RangeESC1` | Template CN (no spaces). |
| `ad_cs_template_display_name` | `Range ESC1` | Display name. |
| `ad_cs_enroll_group` | `Domain Users` | Who may enroll (low-priv on purpose). |
| `ad_cs_clone_from` | `User` | Built-in template to inherit crypto/validity defaults from. |
| `ad_cs_create_esc1_template` | `true` | Set false to install just the CA. |

## If the template step needs finishing

The ESC1 automation uses the `ActiveDirectory` module to create the template object directly, which
can vary by schema. If the debug line reports it didn't publish cleanly, the **CA is still up** and
you can finish the template with your preferred PKI tooling — e.g. the Certificate Templates MMC
(duplicate *User*, enable *Supply in the request*, add *Client Authentication*, grant *Domain Users*
Enroll, remove approval), or a PKI PowerShell module — then `certutil -SetCATemplates +RangeESC1`.
Verifying the misconfiguration with standard cert-abuse audit tooling is itself a useful range
exercise.

## Example (template snippet)

```yaml
- name: dc
  image_family: "windows-2022"
  image_project: "windows-cloud"
  instance_type: "e2-standard-2"
  ip_last_octet: 11
  windows: true
  user_name: Administrator
  roles:
    - role: P4T12ICK.ludus_ar_windows
      vars:
        ludus_ar_windows_password: changeme123!
        ludus_ar_windows_splunk_ip: 10.0.2.10
    - role: P4T12ICK.ar_domain_controller
      vars:
        ar_domain_controller_password: changeme123!
    - role: ad_certificate_services
```
