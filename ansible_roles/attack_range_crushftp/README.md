# attack_range_crushftp

Installs the [CrushFTP](https://www.crushftp.com/) 11 file transfer server on Windows Server, with an Eclipse Temurin 21 JRE.

CrushFTP's download site serves only the newest CrushFTP 11 build, which is patched. To reproduce **CVE-2025-54309** (admin access over HTTPS through AS2 validation, fixed in 11.3.4_23 and 10.8.5), put an older build in the `apps/` folder of the attack_range checkout as `CrushFTP11.zip`. Without that file the role downloads the current build and warns that it isn't vulnerable. Use a vulnerable build only in an isolated lab, never on an internet-facing address.

The role:

- installs Temurin 21 into `ar_crushftp_java_home`
- copies the zip from the controller (or downloads it), extracts it to `ar_crushftp_extract_dir`, and finds `CrushFTP.jar` there
- creates the admin user with `java -jar CrushFTP.jar -a <user> <password>`
- starts CrushFTP in daemon mode (`-d`) from a scheduled task that runs as SYSTEM at boot, and starts it now
- opens FTP (21), HTTPS (443), SFTP (2222), HTTP (8080), and 9090 in the Windows firewall, and waits for port 8080
- optionally forwards `CrushFTP*.log` from the install folder to Splunk. Run `attack_range_windows` first, because it installs the Universal Forwarder.

CrushFTP's web interface is at `http://<host>:8080/`. The admin login is `ar_crushftp_admin_user` / `ar_crushftp_admin_password`.

## Role Variables

| Variable | Default | Meaning |
|---|---|---|
| `ar_crushftp_file` | `CrushFTP11.zip` | Zip in the controller's `apps/` folder |
| `ar_crushftp_path` | `""` | Absolute path of the zip on the controller, instead of `apps/` |
| `ar_crushftp_download_fallback` | `true` | Download the current (patched) build when the zip is missing; `false` fails instead |
| `ar_crushftp_url` | `https://www.crushftp.com/early11/CrushFTP11.zip` | Download URL for the fallback |
| `ar_crushftp_extract_dir` | `C:\CrushFTP` | Folder the zip extracts into |
| `ar_crushftp_admin_user` | `crushadmin` | Admin user |
| `ar_crushftp_admin_password` | `changeme123` | Admin password. CrushFTP advises against special characters here. |
| `ar_crushftp_java_url` | Adoptium Temurin 21 JRE MSI | Java installer |
| `ar_crushftp_java_home` | `C:\Program Files\Java\temurin21-jre` | Java install directory |
| `ar_crushftp_task_name` | `CrushFTP` | Scheduled task that starts CrushFTP |
| `ar_crushftp_max_heap` | `1024M` | Java maximum heap |
| `ar_crushftp_firewall_ports` | 21, 443, 2222, 8080, 9090 | Ports opened in the Windows firewall |
| `ar_crushftp_wait_port` | `8080` | Port the role waits on after the start |
| `ar_crushftp_splunk_monitor` | `true` | Forward the CrushFTP log with the Universal Forwarder |
| `ar_crushftp_splunk_index` | `win` | Splunk index for that log |

## Dependencies

The `ansible.windows` and `community.windows` collections.

## Example Playbook

```yaml
- hosts: crushftp
  roles:
    - role: attack_range_crushftp
      vars:
        ar_crushftp_admin_password: changeme123
```

## License
Apache License 2.0

## Author Information
This role was created by [P4T12ICK](https://github.com/P4T12ICK).
