[Docs](../README.md) › [Template reference](README.md)

# References

A reference reads a value that exists only once the range is built: a public address, the URL of a managed service, or a value a server's provisioning produced. It is written `${<kind>.<name>.<attribute>}` inside a string.

| Reference | Value | Known after |
|---|---|---|
| `${server.<name>.privateIp}` | Private address of the server's first interface | infrastructure |
| `${server.<name>.publicIp}` | Public address. The server needs an interface with `public: true`. | infrastructure |
| `${service.<name>.<attribute>}` | Attribute of a managed service, see [ManagedServiceBinding](managed-service-binding.md) | infrastructure |
| `${output.<server>.<key>}` | Key of the `ar_outputs` fact the server's role set. The step lists the key in `outputs`. | server provisioning |

## Where references are allowed

| Document | Fields | Kinds |
|---|---|---|
| Server | `provisioning[].vars`, `provisioning[].environment` | `server`, `service` |
| Server | `services[].host` | `server`, `service`, `output` |
| ManagedService | `render.vars` | `server`, `service`, `output` |

A reference anywhere else is an error. Provisioning steps cannot read `${output...}`, because managed services are deployed after all servers, and servers in the same build would otherwise depend on each other's results. Order servers with `after` when one role needs another server to be ready.

A string that is exactly one reference takes the value as is, so a number stays a number. A reference inside longer text is replaced by its text, for example `${server.matomo.publicIp}.sslip.io`. `${...}` text that is not one of the kinds above is left unchanged.

Every reference is checked when the documents are loaded: the server or service must exist and have the attribute. A value that is still missing at build time fails the build with the reference in the message.

## Publishing outputs from a role

```yaml
- name: Publish the Matomo address and site id
  ansible.builtin.set_fact:
    ar_outputs:
      site_id: "{{ matomo_site_id.stdout | int }}"
      url: "https://{{ matomo_domain }}/"
```

```yaml
provisioning:
  - type: ansible
    role: attack_range_matomo
    outputs: [site_id, url]
```

After the play, Attack Range copies `ar_outputs` to `ranges/<id>/ansible/outputs/<server>.json` and stores it with the range in `range.yaml`.
