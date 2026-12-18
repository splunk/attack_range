# attack_range_file_server

Turns a Windows Server into a small file server: one folder per user under `ar_file_server_path`, each with a `Documents` folder of sample files, shared over SMB. The files have business-like names (`Payroll_Export_002.docx`) but hold random bytes, so they don't compress or deduplicate, and a backup or exfiltration tool such as restic or rclone moves their full size.

The defaults create 8 users with 25 files of 512 KiB each, about 100 MB. The role adds only missing files, so a second run changes nothing.

## Role Variables

| Variable | Default | Meaning |
|---|---|---|
| `ar_file_server_path` | `C:\Shares\Users` | Folder that holds the user folders |
| `ar_file_server_share_name` | `Users` | SMB share name |
| `ar_file_server_share_full` | `Administrators` | Comma-separated accounts with full access |
| `ar_file_server_share_change` | `Authenticated Users` | Comma-separated accounts with change access |
| `ar_file_server_users` | 8 sample names | User folders to create |
| `ar_file_server_files_per_user` | `25` | Files per user |
| `ar_file_server_file_size_kb` | `512` | Size of each file in KiB |
| `ar_file_server_file_names` | 8 business names | Base names the files cycle through |
| `ar_file_server_file_extensions` | `xlsx`, `docx`, `pdf`, `csv` | Extensions the files cycle through |

## Dependencies

The `ansible.windows` collection.

## Example Playbook

```yaml
- hosts: fileserver
  roles:
    - role: attack_range_file_server
      vars:
        ar_file_server_files_per_user: 100
```

## License
Apache License 2.0

## Author Information
This role was created by [P4T12ICK](https://github.com/P4T12ICK).
