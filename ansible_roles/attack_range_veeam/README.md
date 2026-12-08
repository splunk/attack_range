# attack_range_veeam

Installs [Veeam Backup & Replication](https://www.veeam.com/products/free/backup-recovery.html) Community Edition on a Windows Server and backs up other Attack Range Windows servers with Veeam Agent for Windows, which the backup server manages.

The install uses the `vbr_install` tasks of Veeam's [`veeamhub.veeam.veeam_vas`](https://github.com/VeeamHub/veeam-ansible/tree/master/roles/veeam_vas) role. That role downloads the ISO (about 13 GB) from Veeam's public download server and installs the bundled PostgreSQL. No license file is given, so the server runs as Community Edition, which protects up to 10 instances.

After the install, the role:

1. stores the domain account as Veeam credentials
2. creates a protection group of the hosts in `ar_veeam_protected_hosts`, which pushes the agent to them
3. waits until every host reports the agent as installed
4. creates a daily entire-computer backup job to the default backup repository
5. optionally runs that job once

The protected hosts must accept SMB and RPC from the backup server. On a domain controller, set `ar_domain_controller_disable_domain_firewall: true` in `attack_range_domain_controller`.

## Role Variables

| Variable | Default | Meaning |
|---|---|---|
| `ar_veeam_version` | `"12"` | Major version passed to `veeam_vas` |
| `ar_veeam_domain_netbios` | `ATTACKRANGE` | NetBIOS domain name of the backup account |
| `ar_veeam_username` | `Administrator` | Backup account |
| `ar_veeam_password` | `Pl3ase-k1Ll-me:p` | Password of the backup account |
| `ar_veeam_protected_hosts` | `[]` | Addresses or host names to back up |
| `ar_veeam_protection_group` | `AttackRange-Windows` | Protection group name |
| `ar_veeam_job_name` | `AttackRange-Windows-Backup` | Backup job name |
| `ar_veeam_repository` | `Default Backup Repository` | Target repository |
| `ar_veeam_retention_points` | `7` | Restore points to keep |
| `ar_veeam_schedule_time` | `"22:00"` | Daily start time |
| `ar_veeam_run_initial_backup` | `true` | Run the job once when it is created |

## Dependencies

The `ansible.windows`, `community.windows`, and `veeamhub.veeam` collections.

## Example Playbook

```yaml
- hosts: backup
  roles:
    - role: attack_range_veeam
      vars:
        ar_veeam_protected_hosts:
          - 10.0.2.11
          - 10.0.2.12
```

## License
Apache License 2.0

## Author Information
This role was created by [P4T12ICK](https://github.com/P4T12ICK).
