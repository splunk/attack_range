[Docs](../README.md) › [Template reference](README.md)

# NetworkBinding

A NetworkBinding realizes one [Network](network.md) on one provider. The network document stays free of provider resource names. A provider that cannot realize a function rejects the binding. The network document remains valid.

A [ServerBinding](server-binding.md) is a separate kind. It places a server into the subnet, or port group, that this binding emits for a segment.

## Envelope

| Field | Required | Meaning |
|---|---|---|
| `apiVersion` | yes | `v0.1` |
| `kind` | yes | `NetworkBinding` |
| `metadata.name` | yes | Name of this binding. |

`metadata.name` matches `[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?`.

## Spec

| Field | Required | Meaning |
|---|---|---|
| `network` | yes | `metadata.name` of the network to realize. |
| `provider` | yes | `aws`, `azure`, `gcp`, or `vmware`. |
| `location` | yes | Provider location. The provider defines the legal values. |
| `realize` | yes | Map from network functions to the provider resource kind that implements them. |
| `tags` | no | Tags for every resource of the range. AWS, Azure, and GCP only. See [Tags](../terraform.md#tags). |
| `azure` | when `provider` is `azure` | Azure resource group. |
| `gcp` | no | GCP project. |
| `vmware` | when `provider` is `vmware` | Datacenter and the port group for each segment. |

Azure and VMware require the block that matches `provider`. GCP's block is optional. The other provider blocks are absent. AWS has no provider block.

## `realize` keys

| Key | Realizes |
|---|---|
| `network` | The network and its address space. |
| `segment` | Each segment. |
| `internet` | Each gateway of type `internet`. |
| `nat` | Each gateway of type `nat`. |
| `filter` | Each filter. Required when the network defines one or more filters. |

A key may emit zero, one, or several provider resources. An unknown key is invalid. A key whose value is `existing` records that the function is already present and emits nothing.

## AWS

`location` is a region, for example `eu-central-1`.

| Key | Value | Emission |
|---|---|---|
| `network` | `vpc` | One VPC with the address space CIDR. |
| `segment` | `subnet` | One subnet per segment. |
| `internet` | `internet-gateway` | One internet gateway, plus a default route on the attach segment. |
| `nat` | `nat-gateway` | One NAT gateway in the attach segment, plus a default route on each served segment that reachability selects. |
| `filter` | `security-group` | One security group per filter. Attack Range attaches that group to every interface that lists the filter, and to every interface whose segment lists the filter. |

Every subnet is placed in the first availability zone of `location`, formed by appending `a`. A region of `eu-central-1` places the subnets in `eu-central-1a`. There is no availability zone field to set.

A segment filter is the same security group on each interface in the segment. Attack Range does not create a network ACL. Several groups on one interface allow the union of their rules. The perimeter is applied to ingress sources on `internet` segments before those rules are written.

## Azure

`location` is a region, for example `westeurope`.

| Key | Value | Emission |
|---|---|---|
| `network` | `virtual-network` | One virtual network with the address space CIDR. |
| `segment` | `subnet` | One subnet per segment. |
| `nat` | `nat-gateway` | One NAT gateway associated with each served subnet that reachability selects. |
| `filter` | `network-security-group` | One network security group per interface that has an effective filter set. |

Azure has no standalone internet-gateway resource. Omit the `internet` key. A public address is allocated later by a ServerBinding for an interface that sets `public: true`.

| Field | Required | Meaning |
|---|---|---|
| `azure.resourceGroup` | yes | Base name of the resource group Attack Range creates for the range, named `<resourceGroup>-<id prefix>-<user name>`. It holds the virtual network and every VM whose ServerBinding names no group of its own. |

Azure associates one network security group with a NIC, and a subnet group is combined with the NIC group by intersection. Attack Range merges the segment filters and the interface filters into the NIC group so the effective set allows the union of those rules. It does not attach a second group to the subnet. The perimeter is applied to ingress sources on `internet` segments before those rules are written.

## GCP

`location` is a region, for example `europe-west2`.

| Key | Value | Emission |
|---|---|---|
| `network` | `vpc-network` | One VPC network in custom subnet mode, created without the default internet route. |
| `segment` | `subnetwork` | One subnetwork per segment, with Private Google Access turned on. |
| `internet` | `internet-gateway` | One route from `0.0.0.0/0` to the default internet gateway, limited by network tag to the segments that have an internet gateway or a NAT. |
| `nat` | `cloud-nat` | One Cloud Router and Cloud NAT per NAT gateway, for the served subnetworks that reachability selects. |
| `filter` | `firewall-rule` | VPC firewall rules that target one server each. |

| Field | Required | Meaning |
|---|---|---|
| `gcp.project` | no | Project of the range. When omitted, the project comes from `GOOGLE_PROJECT`, `GOOGLE_CLOUD_PROJECT`, `GCLOUD_PROJECT`, `CLOUDSDK_CORE_PROJECT`, or `gcloud config get-value project`, in that order. |

GCP has no route table per subnet and no subnet firewall. Attack Range maps both onto network tags: every instance carries the tag `segment-<segment>` and the tag `server-<server>`. The internet route and the routes in `spec.routes` are tagged with the segments they start from. A segment with neither an internet gateway nor a NAT has no way out.

Firewall rules target the server tag. A filtered server gets one allow rule per filter rule and a deny-all egress rule. Ingress is denied by GCP's implied rule. A server without filters accepts all traffic from the address space, plus the perimeter sources when it sits on an `internet` segment with a perimeter. The perimeter is applied to ingress sources on `internet` segments before those rules are written.

A Compute Engine instance has one interface per VPC network, and a range is one network. A server with more than one interface is rejected.

`tags` become labels on every resource that supports them. Keys and values are lowercased, and characters other than letters, digits, `_`, and `-` become `_`.

## VMware

`location` is the site or vCenter name, for example `site-1`. v0.1 maps the network onto port groups that already exist.

| Key | Value | Emission |
|---|---|---|
| `network` | `existing` | No network object is created. |
| `segment` | `port-group` | Each segment is identified with an existing port group. |
| `internet` | `existing` | The upstream gateway of the edge port group. |
| `nat` | `existing` | The upstream gateway already provides egress for the private port group. |
| `filter` | `existing` | No firewall is emitted. The port group already enforces the filters, and the upstream gateway already admits the perimeter sources. |

A VMware binding rejects `tags`, network `routes`, and interfaces with `public: true`. VMware ranges get no WireGuard gateway, so the machine that runs Attack Range must reach the port groups directly.

| Field | Required | Meaning |
|---|---|---|
| `vmware.datacenter` | yes | Datacenter that holds the port groups. |
| `vmware.segments.<name>.portGroup` | yes | Existing port group for that segment. Every segment in the network has an entry. |

## Examples

AWS, from `templates/aws/ar_aws_splunk_windows`:

```yaml
apiVersion: v0.1
kind: NetworkBinding
metadata:
  name: ar-aws
spec:
  network: ar
  provider: aws
  location: eu-west-2
  realize:
    network: vpc
    segment: subnet
    internet: internet-gateway
    nat: nat-gateway
    filter: security-group
```

Azure, from `templates/azure/ar_azure_splunk_windows`:

```yaml
apiVersion: v0.1
kind: NetworkBinding
metadata:
  name: ar-azure
spec:
  network: ar
  provider: azure
  location: westeurope
  realize:
    network: virtual-network
    segment: subnet
    nat: nat-gateway
    filter: network-security-group
  azure:
    resourceGroup: ar
```

GCP, from `templates/gcp/ar_gcp_splunk_windows`:

```yaml
apiVersion: v0.1
kind: NetworkBinding
metadata:
  name: ar-gcp
spec:
  network: ar
  provider: gcp
  location: europe-west2
  realize:
    network: vpc-network
    segment: subnetwork
    internet: internet-gateway
    nat: cloud-nat
    filter: firewall-rule
  # The project comes from GOOGLE_CLOUD_PROJECT or gcloud config unless set here.
  # gcp:
  #   project: my-project
```

VMware:

```yaml
apiVersion: v0.1
kind: NetworkBinding
metadata:
  name: ar-vmware
spec:
  network: ar
  provider: vmware
  location: site-1
  realize:
    network: existing
    segment: port-group
    internet: existing
    nat: existing
    filter: existing
  vmware:
    datacenter: dc-1
    segments:
      public:
        portGroup: lab-public
      mgmt:
        portGroup: lab-mgmt
```

The four bindings are alternative realizations of the same network and can sit in one template folder.
