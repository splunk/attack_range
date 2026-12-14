[Docs](README.md)

# Terraform

Attack Range turns a range's documents into Terraform code, one renderer per provider, and runs `terraform` to create, change, and destroy the infrastructure. You don't write Terraform yourself, but it helps to know where the code and the state live.

## Generated code

The code for a range is in `~/.attack_range/ranges/<id>/terraform/`. Attack Range writes it again from the range's documents, so edits to it don't last. Change the documents with `update` instead.

| Provider | Terraform provider | Notes |
|---|---|---|
| AWS | `hashicorp/aws` | VPC, subnets, internet and NAT gateways, security groups, network interfaces, elastic IPs, instances, the EC2 key pair, and Amplify apps |
| Azure | `hashicorp/azurerm` | Resource group, virtual network, subnets, NAT gateways, network security groups, NICs, public IPs, and VMs |
| VMware | `hashicorp/vsphere` | VMs cloned from templates onto existing port groups |

Terraform 1.10 or newer is required.

## State

| Provider | State is stored in |
|---|---|
| AWS | S3 bucket `attack-range-tfstate-<account id>-<region>`. Versioned, encrypted, public access blocked, locked with S3 lock files. |
| Azure | Storage account `artfstate<hash>` in resource group `attack-range-tfstate`, container `tfstate`, locked with blob leases |
| VMware | `terraform.tfstate` in the range's `terraform/` folder |

All ranges in an account (or subscription) and region share the bucket or storage account. Attack Range creates it on first use and never deletes it, not even on `destroy`. Each range has its own key, `<prefix>/<range id>/terraform.tfstate`, so ranges never share state.

`build --local-state` keeps the state in the range folder instead. Later commands on that range use the same choice. Local state left in a range folder that uses remote state is copied into the remote store on the next run.

| Variable | Overrides |
|---|---|
| `ATTACK_RANGE_STATE_PREFIX` | Key prefix. Default `attack-range`. |
| `ATTACK_RANGE_STATE_BUCKET` | S3 bucket name |
| `ATTACK_RANGE_STATE_RESOURCE_GROUP` | Azure resource group |
| `ATTACK_RANGE_STATE_STORAGE_ACCOUNT` | Azure storage account |

## SSH keys

An AWS build creates a 2048-bit RSA key pair in `ranges/<id>/keys/` and imports the public key as an EC2 key pair named `key-<id prefix>-<user name>`. Every server of the range uses it, including the WireGuard gateway. `destroy` deletes the EC2 key pair. The private key stays in the range folder until the folder is deleted.

On Azure, Linux VMs get the same public key for `access.username`, and password login is turned off.

## Tags

Every resource gets a `Name` tag and an `attack-range` tag with the range's name. A `NetworkBinding` can add tags for every resource of the range, for example to meet an account's tagging policy:

```yaml
kind: NetworkBinding
spec:
  network: ar
  provider: aws
  location: eu-west-2
  tags:
    environment: lab
    owner: detection-team
```

| Provider | How the tags are applied |
|---|---|
| AWS | `default_tags` of the AWS provider, so every taggable resource gets them |
| Azure | Merged into the tags of every taggable resource |
| VMware | Not supported. A VMware binding with tags is rejected. |

Keys have 1 to 128 characters and values at most 256. Keys must not start with `aws:` or `azure`, must not contain `< > % & \ ? /`, and must not be `Name` or `attack-range`.

## Cleaning up by hand

If a range folder is lost but its resources remain, delete them in the cloud console. Find them by their `attack-range` tag or by the `-<id prefix>-<user name>` suffix in their names.
