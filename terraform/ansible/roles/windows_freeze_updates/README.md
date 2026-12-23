# windows_freeze_updates

A small, reusable role that **freezes a Windows node's patch level** so a chosen (possibly
vulnerable) state is not auto-corrected by Windows Update over the life of a detection /
purple-team range. Drop it on any Windows host in the template, or include it from a target role.

## Why it exists

On a long-running range you often want a node to *stay* at a known patch level — otherwise Windows
quietly updates it and a vulnerability you were testing against disappears. Simply stopping the
`wuauserv` service is **not enough on Server 2022**: the Update Orchestrator (`UsoSvc`) and the
Update Medic (`WaaSMedicSvc`) restart it. This role closes all three doors.

## What it does

1. Sets the `NoAutoUpdate` policy (`HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU`).
2. Disables and stops the `wuauserv` service.
3. Sets the `Start` value of `WaaSMedicSvc` and `UsoSvc` to `4` (disabled), so they can't re-enable
   updates.
4. Reads the state back and reports it (e.g. `wuauserv=Stopped/Disabled NoAutoUpdate=1`).

All steps are idempotent and gated on `windows_freeze_updates_enabled`.

## Variables

| Variable | Default | Notes |
|---|---|---|
| `windows_freeze_updates_enabled` | `true` | Set `false` to let the node update normally. |

## Usage

Directly on a host in the template:

```yaml
- name: dc
  windows: true
  roles:
    - role: windows_freeze_updates
    - role: P4T12ICK.ludus_ar_windows
      vars: { ludus_ar_windows_password: changeme123! }
    - role: P4T12ICK.ar_domain_controller
```

Or included from a vulnerable-target role (as `vuln_iis_aspnet` does):

```yaml
- name: Freeze the patch level
  ansible.builtin.include_role:
    name: windows_freeze_updates
  vars:
    windows_freeze_updates_enabled: "{{ vuln_iis_disable_windows_update }}"
```

## Reversing it

To let a node update again, run with `windows_freeze_updates_enabled: false` (this role won't
re-enable anything — it only freezes), or manually: set `wuauserv` start to `Manual`, remove the
`NoAutoUpdate` value, and restore `WaaSMedicSvc`/`UsoSvc` `Start` to their defaults (`3`/`2`).
