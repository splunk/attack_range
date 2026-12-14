[Docs](../README.md)

# Template reference

These pages define every field of the six document kinds, API version `v0.1`. For an introduction, start with [Templates](../templates.md).

| Kind | Page | One per |
|---|---|---|
| `Network` | [Network](network.md) | template |
| `NetworkBinding` | [NetworkBinding](network-binding.md) | provider |
| `Server` | [Server](server.md) | machine |
| `ServerBinding` | [ServerBinding](server-binding.md) | machine and provider |
| `ManagedService` | [ManagedService](managed-service.md) | hosted service |
| `ManagedServiceBinding` | [ManagedServiceBinding](managed-service-binding.md) | hosted service and provider |

[References](references.md) explains `${server...}`, `${service...}`, and `${output...}` values.

## Conventions

- Keys are camelCase. Unknown keys are invalid, so a typo fails validation instead of being ignored.
- The snake_case form of a key is accepted too, such as `ami_name_filter` for `amiNameFilter`. Some bundled templates use it.
- Names (`metadata.name`, zones, segments, gateways, filters) match `[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?`: 1 to 63 lowercase letters, digits, and hyphens, not starting or ending with a hyphen.
- `$USER$` and `$PASSWORD$` anywhere in a document are replaced with the values in `config.yaml` when the range is loaded.
- "Attack Range" in these pages means the part that turns documents into Terraform code and Ansible inventory. It reserves addresses, attaches filters, and places servers.

## Validation

Attack Range validates all documents before it runs Terraform. Among other things:

- every name a document refers to exists: a binding's network or server, a segment's zone, an interface's segment and filters, a step's `after` servers
- every address lies inside its segment, isn't reserved, and is unique in the network
- every server and managed service has a binding for the chosen provider
- all bindings use the same `location`
- each `${...}` reference names an existing server or service and an attribute it has
