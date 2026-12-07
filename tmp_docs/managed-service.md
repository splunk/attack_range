# ManagedService

A ManagedService is a resource of the range that is not a guest: a hosted website today, and later other cloud or SaaS offerings such as an identity provider. It says *what* the service is. A [ManagedServiceBinding](managed-service-binding.md) says which provider offering realizes it, the same way a [ServerBinding](server-binding.md) realizes a [Server](server.md).

Managed services are created with the infrastructure and their content is deployed last, after every server is provisioned. That order lets content carry values that provisioning produced, such as the site id a Matomo server created.

## Envelope

| Field | Required | Meaning |
|---|---|---|
| `apiVersion` | yes | `v0.1` |
| `kind` | yes | `ManagedService` |
| `metadata.name` | yes | Name of the service. It must not be the name of a server. |

## Spec

| Field | Required | Meaning |
|---|---|---|
| `type` | yes | Kind of service. `static-site` is the only type so far. |

### `static-site`

A website of static files (HTML, CSS, JavaScript, images) served over HTTPS.

| Field | Required | Meaning |
|---|---|---|
| `source.path` | yes | Folder under `content/` next to the template documents. Every file in it is deployed. A relative path without `..`. |
| `render.files` | no | Files, relative to the source folder, in which `{{ name }}` is replaced before deployment. |
| `render.vars` | no | Values for the placeholders. A value may hold [references](references.md), including `${output...}`. A placeholder with no value fails the deployment. |

```yaml
apiVersion: v0.1
kind: ManagedService
metadata:
  name: website
spec:
  type: static-site
  source:
    path: website            # content/website/
  render:
    files:
      - index.html
    vars:
      matomo_url: ${output.matomo.url}
      matomo_site_id: ${output.matomo.site_id}
```

## Template layout

```
my_template/
  ar.network.yaml
  website.managed-service.yaml
  website.managed-service-binding.aws.yaml
  content/
    website/
      index.html
      style.css
```

`build` copies the content folders into the range, so later edits to the template do not change a built range. `update add PATH` copies the content folders of the documents at `PATH` again.

## Adding a service type

1. Add a spec class with a new `type` literal in `attack_range/domain/entities/managed_service.py` and put it in the `ManagedServiceSpec` union.
2. Add a `realize` value to the binding and list it in `REALIZERS` and `SERVICE_ATTRIBUTES` in `managed_service_binding.py`.
3. Add a Terraform realizer under `attack_range_infrastructure/terraform/renderers/services/` and register it for `(provider, realize)`.
4. If the service has content to publish, add a deployer under `attack_range_infrastructure/services/` and register it in `ContentServiceDeployer`.
