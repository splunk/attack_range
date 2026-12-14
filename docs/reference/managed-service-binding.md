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
| `provider` | yes | `aws`. |
| `location` | yes | Same location as the NetworkBinding. |
| `realize` | yes | Provider offering. It must be able to implement the service `type`. |

| Service type | `realize` |
|---|---|
| `static-site` | `amplify-app` (AWS) |

Each managed service needs exactly one binding for the provider the range is built on. v0.1 has AWS offerings only, so a template with managed services builds on AWS.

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
