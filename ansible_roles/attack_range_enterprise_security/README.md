# Ansible Role: Attack Range Enterprise Security

Installs Splunk Enterprise Security on a Splunk server in [Attack Range](https://github.com/splunk/attack_range). Run it after Splunk is installed by [`ansible-role-for-splunk`](https://github.com/splunk/ansible-role-for-splunk).

ES is licensed, so it is not downloaded. Put the package from Splunkbase on the controller, in the `apps/` folder of the attack_range checkout.

## Role Variables

See `defaults/main.yml`:

```yaml
ar_enterprise_security_password: changeme123!
ar_enterprise_security_file: splunk-enterprise-security_851.spl
ar_enterprise_security_apps_folder: "{{ lookup('ansible.builtin.env', 'ATTACK_RANGE_APPS_DIR') }}"
ar_enterprise_security_path: ""          # absolute path of the package, overrides the folder
ar_enterprise_security_force: false
```

Attack Range sets `ATTACK_RANGE_APPS_DIR` to the `apps/` folder of its checkout (`/app/apps` in Docker).

## What This Role Does

1. Skips the install when `SplunkEnterpriseSecuritySuite` is already installed, unless `ar_enterprise_security_force` is true.
2. Removes the ML Toolkit and Python for Scientific Computing when present.
3. Copies the package to the server and installs it through the REST API.
4. Restarts Splunk and runs `| essinstall --ssl_enablement auto` as the `splunk` user. This takes 15 to 20 minutes.
5. Restarts Splunk again.

## Example

```yaml
- type: ansible
  role: attack_range_enterprise_security
  repository: https://github.com/splunk/attack_range
  revision: ar_v6
  rolePath: ansible_roles/attack_range_enterprise_security
  vars:
    ar_enterprise_security_password: $PASSWORD$
    ar_enterprise_security_file: splunk-enterprise-security_851.spl
```

## License

Apache License 2.0
