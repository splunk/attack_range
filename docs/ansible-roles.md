[Docs](README.md)

# Ansible roles

These roles live in [`ansible_roles/`](../ansible_roles). Each role has a README with all its variables. Templates use them as provisioning steps and clone them from GitHub:

```yaml
- type: ansible
  role: attack_range_windows
  repository: https://github.com/splunk/attack_range
  revision: ar_v6
  rolePath: ansible_roles/attack_range_windows
  vars: { ... }
```

Any other role works the same way, from Ansible Galaxy (`role` alone) or from a git repository. See [Provisioning](provisioning.md).

| Role | Target | Does |
|---|---|---|
| [`attack_range_windows`](#attack_range_windows) | Windows | Logging, Sysmon, Universal Forwarder, Atomic Red Team |
| [`attack_range_domain_controller`](#attack_range_domain_controller) | Windows | Creates the `attackrange.local` forest |
| [`attack_range_domain_join`](#attack_range_domain_join) | Windows | Joins the domain |
| [`attack_range_guacamole`](#attack_range_guacamole) | Ubuntu | Browser access to RDP and SSH |
| [`attack_range_atomic_red_team`](#attack_range_atomic_red_team) | Windows, Linux | Runs Atomic Red Team tests |
| [`attack_range_activemq`](#attack_range_activemq) | Windows | Vulnerable Apache ActiveMQ |
| [`attack_range_veeam`](#attack_range_veeam) | Windows | Veeam Backup & Replication |
| [`attack_range_matomo`](#attack_range_matomo) | Ubuntu 24.04 | Matomo web analytics with TLS |
| [`attack_range_cisco_fmc`](#attack_range_cisco_fmc) | Controller | Configures Cisco FMC and registers FTD |
| [`attack_range_splunk_syslog`](#attack_range_splunk_syslog) | Splunk server | Syslog inputs for Cisco events |
| [`attack_range_enterprise_security`](#attack_range_enterprise_security) | Splunk server | Installs Splunk Enterprise Security |

The Splunk server itself uses Splunk's [`ansible-role-for-splunk`](https://github.com/splunk/ansible-role-for-splunk) (`role: splunk`, `rolePath: roles/splunk`). The bundled templates run it twice: once with `deployment_task: check_splunk.yml` to install Splunk, and once with `deployment_task: configure_apps.yml` to deploy apps from S3.

## attack_range_windows

Source: [`ansible_roles/attack_range_windows`](../ansible_roles/attack_range_windows)

Prepares a Windows server for detection testing and sends its logs to Splunk:

- turns off Microsoft Defender
- enables PowerShell script block and module logging, and command lines in process creation events (4688)
- installs Sysmon and the Splunk Universal Forwarder, and forwards Windows event logs, Sysmon, and PowerShell logs
- installs Atomic Red Team

| Variable | Default | Meaning |
|---|---|---|
| `attack_range_windows_splunk_ip` | `10.2.20.1` | Splunk server the forwarder sends to. The templates set `10.0.2.10`. |
| `attack_range_windows_uf_url` | Universal Forwarder 10.6.2.5 | Forwarder installer |
| `attack_range_windows_password` | `changeme123!` | Administrator password. The templates set `$PASSWORD$`. |
| `attack_range_windows_install_additional_tools` | `false` | Also install Chocolatey and the packages in `attack_range_windows_additional_tools` |
| `attack_range_windows_additional_tools` | Firefox, Git, Notepad++, 7-Zip, Python | Chocolatey packages to install, such as `googlechrome` |

## attack_range_domain_controller

Source: [`ansible_roles/attack_range_domain_controller`](../ansible_roles/attack_range_domain_controller)

Promotes the server to the first domain controller of a new forest, `attackrange.local`.

| Variable | Default | Meaning |
|---|---|---|
| `ar_domain_controller_password` | | Safe mode password. The templates set `$PASSWORD$`. |
| `ar_domain_controller_disable_domain_firewall` | `false` | Turn off the domain firewall profile, for tools that need SMB and RPC, such as Veeam |

Collections: `ansible.windows`, `microsoft.ad`.

## attack_range_domain_join

Source: [`ansible_roles/attack_range_domain_join`](../ansible_roles/attack_range_domain_join)

Points the server's DNS at the domain controller and joins `attackrange.local`. It keeps retrying while the domain controller is still provisioning. Use `after: [<dc server>]` on the step as well.

| Variable | Meaning |
|---|---|
| `ar_domain_join_password` | Domain administrator password |
| `ar_domain_join_domain_controller_ip` | Address of the domain controller |

Collections: `ansible.windows`, `microsoft.ad`.

## attack_range_guacamole

Source: [`ansible_roles/attack_range_guacamole`](../ansible_roles/attack_range_guacamole)

Installs [Apache Guacamole](https://guacamole.apache.org/) on Tomcat, so you can open RDP and SSH sessions in the browser at `http://<server>:8080/guacamole`.

| Variable | Meaning |
|---|---|
| `ar_guacamole_password` | Password of the Guacamole `admin` user |
| `ar_guacamole_servers` | Connections: `name`, `protocol` (`rdp` or `ssh`), `hostname`, `port`, `username`, and `password` or `private_key` |

## attack_range_atomic_red_team

Source: [`ansible_roles/attack_range_atomic_red_team`](../ansible_roles/attack_range_atomic_red_team)

Installs [Atomic Red Team](https://github.com/redcanaryco/atomic-red-team) if it is missing and runs the selected tests, with their prerequisites and cleanup. Works on Windows and Ubuntu.

| Variable | Default | Meaning |
|---|---|---|
| `ar_atomic_red_team_techniques` | `[]` | Technique ids. Runs every test of each technique. |
| `ar_atomic_red_team_atomics` | `[]` | Single tests: `guid`, and optionally `technique` (found from the guid when missing) and `input_args` |
| `ar_atomic_red_team_atomic_files` | `[]` | Your own atomic YAML files, by `path` on the controller or inline `content` |
| `ar_atomic_red_team_repo_owner` | `redcanaryco` | GitHub owner of the `atomic-red-team` repository the atomics come from |
| `ar_atomic_red_team_branch` | `master` | Branch of that repository. Cannot contain `/`. |
| `ar_atomic_red_team_input_args` | `{}` | Input arguments passed to `Invoke-AtomicTest -InputArgs` for every test |
| `ar_atomic_red_team_timeout_seconds` | `60` | Time limit for each test |
| `ar_atomic_red_team_results_path` | `""` | File on the controller that receives the results as JSON |

The atomics folder records the repository and branch it came from, and a run that asks for another source installs it again. The role prints a summary of the tests that succeeded and failed, with each test's output, prerequisites, cleanup, and the exit codes from the execution log. The web console's Adversary Simulation tab runs this role.

## attack_range_activemq

Source: [`ansible_roles/attack_range_activemq`](../ansible_roles/attack_range_activemq)

Installs Apache ActiveMQ Classic as a Windows service, with a Temurin 17 JDK. The default version, 5.18.2, is vulnerable to **CVE-2023-46604**, remote code execution over OpenWire on TCP 61616. Use it only in an isolated lab. The web console is at `http://<server>:8161/admin` (`admin` / `admin`). Run `attack_range_windows` first if you want the ActiveMQ logs forwarded to Splunk.

| Variable | Default | Meaning |
|---|---|---|
| `ar_activemq_version` | `5.18.2` | ActiveMQ release |
| `ar_activemq_sha512` | checksum of 5.18.2 | Set to `""` when you change the version |
| `ar_activemq_splunk_monitor` | `true` | Forward `activemq.log` and `audit.log` |
| `ar_activemq_splunk_index` | `win` | Splunk index for those logs |

Collections: `ansible.windows`, `community.windows`.

## attack_range_veeam

Source: [`ansible_roles/attack_range_veeam`](../ansible_roles/attack_range_veeam)

Installs Veeam Backup & Replication Community Edition (the ISO is about 13 GB) and backs up other Windows servers with Veeam Agent: it creates a protection group, waits for the agents, creates a daily backup job, and optionally runs it once. The protected servers must accept SMB and RPC from the backup server.

| Variable | Default | Meaning |
|---|---|---|
| `ar_veeam_domain_netbios` | `ATTACKRANGE` | Domain of the backup account |
| `ar_veeam_username`, `ar_veeam_password` | | Backup account |
| `ar_veeam_protected_hosts` | `[]` | Servers to back up |
| `ar_veeam_run_initial_backup` | `true` | Take one restore point at the end of provisioning |

Collections: `ansible.windows`, `community.windows`, `veeamhub.veeam`.

## attack_range_crushftp

Source: [`ansible_roles/attack_range_crushftp`](../ansible_roles/attack_range_crushftp)

Installs CrushFTP 11 on Windows Server with a Temurin 21 JRE, creates an admin user, and starts CrushFTP at boot from a scheduled task that runs as SYSTEM. The web interface is at `http://<server>:8080/`. The role installs the zip in the controller's `apps/` folder (`apps/CrushFTP11.zip`), or else downloads the current, patched build. Put a build older than 11.3.4_23 there to reproduce **CVE-2025-54309**, and use it only in an isolated lab. Run `attack_range_windows` first if you want `CrushFTP.log` forwarded to Splunk.

| Variable | Default | Meaning |
|---|---|---|
| `ar_crushftp_file` | `CrushFTP11.zip` | Zip in `apps/` |
| `ar_crushftp_download_fallback` | `true` | Download the current build when the zip is missing |
| `ar_crushftp_admin_user`, `ar_crushftp_admin_password` | `crushadmin`, `changeme123` | Admin login |
| `ar_crushftp_firewall_ports` | 21, 443, 2222, 8080, 9090 | Ports opened in the Windows firewall |
| `ar_crushftp_splunk_monitor` | `true` | Forward the CrushFTP log |
| `ar_crushftp_splunk_index` | `win` | Splunk index for that log |

Collections: `ansible.windows`, `community.windows`.

## attack_range_file_server

Source: [`ansible_roles/attack_range_file_server`](../ansible_roles/attack_range_file_server)

Creates one folder per user under `C:\Shares\Users`, fills each user's `Documents` folder with files of random bytes and business-like names, and shares the folder over SMB as `Users`. The defaults make about 100 MB. Random bytes don't compress or deduplicate, so exfiltration tools such as restic or rclone move the full size.

| Variable | Default | Meaning |
|---|---|---|
| `ar_file_server_path` | `C:\Shares\Users` | Shared folder |
| `ar_file_server_share_name` | `Users` | Share name |
| `ar_file_server_users` | 8 sample names | User folders |
| `ar_file_server_files_per_user` | `25` | Files per user |
| `ar_file_server_file_size_kb` | `512` | Size of each file |

Collections: `ansible.windows`.

## attack_range_matomo

Source: [`ansible_roles/attack_range_matomo`](../ansible_roles/attack_range_matomo)

Installs [Matomo](https://matomo.org/) behind nginx and PHP-FPM, with MariaDB and a Let's Encrypt certificate. The server needs a public address with ports 80 and 443 open. The role publishes `site_id` and `url` as [outputs](provisioning.md#outputs).

| Variable | Default | Meaning |
|---|---|---|
| `matomo_domain` | | Public host name, such as `${server.matomo.publicIp}.sslip.io` |
| `matomo_site_url` | | Website to track, such as `${service.website.url}` |
| `matomo_admin_user`, `matomo_admin_password` | `admin` | Matomo superuser |
| `matomo_letsencrypt` | `true` | Request a certificate with certbot |

## attack_range_cisco_fmc

Source: [`ansible_roles/attack_range_cisco_fmc`](../ansible_roles/attack_range_cisco_fmc)

Waits for a Cisco Secure Firewall Management Center (FMCv) to come up, registers a Threat Defense (FTDv), and deploys an access, NAT, and intrusion policy. It can also send FMC audit logs and FTD events to Splunk over syslog. The role calls the FMC REST API from the controller, so its step sets `connection: local`.

Common variables: `ar_cisco_fmc_password`, `ar_cisco_fmc_host`, `ar_cisco_fmc_ftd_name`, `ar_cisco_fmc_ftd_mgmt_ip`, `ar_cisco_fmc_reg_key`, `ar_cisco_fmc_nat_id`, `ar_cisco_fmc_ftd_outside_ip`, `ar_cisco_fmc_ftd_inside_ip`, `ar_cisco_fmc_syslog_host`, `ar_cisco_fmc_syslog_port`, and `ar_cisco_fmc_splunk_port`. Leave `ar_cisco_fmc_ftd_mgmt_ip` empty to configure only the FMC.

## attack_range_splunk_syslog

Source: [`ansible_roles/attack_range_splunk_syslog`](../ansible_roles/attack_range_splunk_syslog)

Adds a `syslog` index and syslog inputs to the Attack Range add-on on a Splunk server:

| Port (UDP and TCP) | Sourcetype |
|---|---|
| 514 | `cisco:fmc:audit` |
| 1514 | `cisco:ftd:syslog` |

It also lets Splunk bind ports below 1024. Run it after Splunk is installed.

## attack_range_enterprise_security

Source: [`ansible_roles/attack_range_enterprise_security`](../ansible_roles/attack_range_enterprise_security)

Installs Splunk Enterprise Security on a Splunk server and runs `essinstall`. Run it after Splunk is installed. It skips the install when ES is already present. ES is licensed, so the role copies the package from the controller instead of S3. It reads `ar_enterprise_security_file` from the `apps/` folder of the attack_range checkout, which the provisioner passes in `ATTACK_RANGE_APPS_DIR` (`/app/apps` in Docker, mounted from `../apps`).

| Variable | Meaning |
|---|---|
| `ar_enterprise_security_password` | Password of the Splunk `admin` user |
| `ar_enterprise_security_file` | File name of the ES package, such as `splunk-enterprise-security_851.spl` |
| `ar_enterprise_security_path` | Absolute path of the package on the controller, instead of `apps/<file>` |
| `ar_enterprise_security_force` | Install even when ES is already on the server |

## The WireGuard gateway role

`attack_range.wireguard`, in [`attack_range_infrastructure/config/wireguard/roles/`](../attack_range_infrastructure/config/wireguard/roles), configures the gateway that Attack Range adds to every AWS, Azure, and GCP range. You don't use it in templates.
