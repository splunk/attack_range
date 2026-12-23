# kali_bootstrap (bundled role)

Converts a Debian cloud image into Kali Linux (rolling). GCP has no official Kali image, so GCP
templates start from `debian-12` (`debian-cloud`) and run this role before `P4T12ICK.ar_kali`.
On a genuine Kali image the role does nothing. Completion is recorded in `/etc/kali_bootstrap_done`, and a half-finished conversion (from a failed or interrupted run) is resumed on retry.

The role ships in this repository (a dot-free role name under `terraform/ansible/roles/`), so
Attack Range uses it directly and does not install it from Ansible Galaxy.

## What it does

1. Downloads the Kali archive keyring.
2. Disables the Debian apt sources and points `/etc/apt/sources.list` at `kali-rolling`.
   Other sources (such as Google's guest-agent repository) are left alone.
3. Runs a non-interactive `full-upgrade` through `/usr/local/sbin/kali-bootstrap-apt`, which
   repairs (`dpkg --configure -a`, `apt-get --fix-broken install`) and retries up to 3 times,
   keeping existing config files. Full apt output goes to `/var/log/kali_bootstrap.log`.
4. Installs systemd-boot into the EFI partition (including the `EFI/BOOT` fallback path GCE
   boots from) and registers the Kali kernel. The GCE image's original GRUB loader can't boot
   the upgraded system, so without this the VM stops in the UEFI firmware menu after rebooting.
5. Installs the Kali metapackages in `kali_bootstrap_metapackages` (default `kali-linux-headless`).
6. Configures DHCP for every Ethernet interface with systemd-networkd. Kali renames the NIC
   (`ens4` becomes `eth0`) and the Debian image's netplan config stops applying, so without
   this the VM comes back from the reboot with no network.
7. Reboots and checks that the host now reports Kali.

Expect the conversion to add roughly 15–30 minutes to the build.

## Variables

See `defaults/main.yml`. The most useful one:

- `kali_bootstrap_metapackages`: `[kali-linux-headless]` by default. Use `[kali-linux-core]` for a
  quicker, minimal build, or `[kali-linux-default]` for the full tool set.

## Usage

```yaml
- name: kali
  image_family: "debian-12"
  image_project: "debian-cloud"
  instance_type: "e2-standard-2"
  ip_last_octet: 12
  linux: true
  user_name: kali
  roles:
  - kali_bootstrap
  - role: P4T12ICK.ar_kali
```
