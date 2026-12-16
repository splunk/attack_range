[Docs](../README.md) › [Template reference](README.md)

# ManagedService

A ManagedService is a resource of the range that is not a guest. In v0.1 that is a static website on AWS, Azure, or GCP. Other cloud or SaaS offerings, such as an identity provider, can follow. It says *what* the service is. A [ManagedServiceBinding](managed-service-binding.md) says which provider offering realizes it, the same way a [ServerBinding](server-binding.md) realizes a [Server](server.md).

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

```text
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

See [Develop: adding a managed service type](../development.md#adding-a-managed-service-type).
