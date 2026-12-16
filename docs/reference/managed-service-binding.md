[Docs](../README.md) › [Template reference](README.md)

# ManagedServiceBinding

A ManagedServiceBinding realizes one [ManagedService](managed-service.md) with one provider offering.

## Envelope

| Field | Required | Meaning |
|---|---|---|
| `apiVersion` | yes | `v0.1` |
| `kind` | yes | `ManagedServiceBinding` |
| `metadata.name` | yes | Name of this binding. |

## Spec

| Field | Required | Meaning |
|---|---|---|
| `service` | yes | `metadata.name` of the managed service. |
| `provider` | yes | `aws`, `azure`, or `gcp`. |
| `location` | yes | Same location as the NetworkBinding. |
| `realize` | yes | Provider offering. It must be able to implement the service `type`. |

| Service type | `realize` |
|---|---|
| `static-site` | `amplify-app` (AWS), `storage-static-website` (Azure), `storage-bucket-website` (GCP) |

Each managed service needs exactly one binding for the provider the range is built on.

## AWS `amplify-app`

An AWS Amplify Hosting app with one branch. The app has no repository: the site is uploaded as a zip (manual deployment) after the servers are provisioned. Destroying the range deletes the app.

| Field | Required | Meaning |
|---|---|---|
| `amplify.branch` | no | Branch name. Default `main`. |
| `amplify.stage` | no | `PRODUCTION` (default), `BETA`, `DEVELOPMENT`, or `EXPERIMENTAL`. |
| `amplify.rewrites` | no | Redirect and rewrite rules: `source`, `target`, and `status` (default `"200"`). |

Attributes, read as `${service.<name>.<attribute>}`:

| Attribute | Value |
|---|---|
| `url` | `https://<branch>.<defaultDomain>` |
| `appId` | Amplify app id |
| `branch` | Branch name |
| `defaultDomain` | `<appId>.amplifyapp.com` |

```yaml
apiVersion: v0.1
kind: ManagedServiceBinding
metadata:
  name: website-aws
spec:
  service: website
  provider: aws
  location: eu-west-2
  realize: amplify-app
  amplify:
    branch: main
```

## Azure `storage-static-website`

A StorageV2 account in the range's resource group with its static website turned on. The site is uploaded to the `$web` container with `az storage blob upload-batch` after the servers are provisioned. The upload uses the account key, which the Azure CLI looks up with your login, so the account must allow shared key access. Destroying the range deletes the account.

The account name is the service name without dashes, shortened so that the first group of the range id fits in 24 characters, for example `websitee6fffcb8`.

| Field | Required | Meaning |
|---|---|---|
| `storage.indexDocument` | no | Page served for `/` and every folder. Default `index.html`. |
| `storage.error404Document` | no | Page served when a path has no file. |

Attributes, read as `${service.<name>.<attribute>}`:

| Attribute | Value |
|---|---|
| `url` | `https://<accountName>.<zone>.web.core.windows.net/` |
| `accountName` | Storage account name |
| `hostname` | Host name of `url` |

```yaml
apiVersion: v0.1
kind: ManagedServiceBinding
metadata:
  name: website-azure
spec:
  service: website
  provider: azure
  location: westeurope
  realize: storage-static-website
  storage:
    indexDocument: index.html
```

## GCP `storage-bucket-website`

A Cloud Storage bucket in the range's region whose objects anyone can read (`allUsers` has `roles/storage.objectViewer`). The site is uploaded with the Cloud Storage client library and Application Default Credentials after the servers are provisioned. Objects the site no longer has are deleted. Destroying the range deletes the bucket and its objects.

The bucket name is the lowercased resource name `<service>-<id prefix>-<user name>`, for example `website-e6fffcb8-ada`. There is no load balancer or domain, so the site is served from `https://storage.googleapis.com/<bucket>/`.

A project or organization that enforces public access prevention blocks the public read. Allow it for this bucket, or build on another provider.

| Field | Required | Meaning |
|---|---|---|
| `bucket.indexDocument` | no | Page `url` points at, and the bucket's main page suffix. Default `index.html`. |
| `bucket.error404Document` | no | The bucket's not-found page. |

GCP applies the main page and not-found page only when a bucket is served through a custom domain, so on `storage.googleapis.com` links within the site use full object paths.

Attributes, read as `${service.<name>.<attribute>}`:

| Attribute | Value |
|---|---|
| `url` | `https://storage.googleapis.com/<bucket>/<indexDocument>` |
| `bucket` | Bucket name |
| `hostname` | `storage.googleapis.com` |

```yaml
apiVersion: v0.1
kind: ManagedServiceBinding
metadata:
  name: website-gcp
spec:
  service: website
  provider: gcp
  location: europe-west2
  realize: storage-bucket-website
  bucket:
    indexDocument: index.html
```
