[Docs](README.md)

# Networking and the VPN

## How a range is laid out

The bundled templates all share one layout, and most labs can use it too:

```text
                         internet
                            │
            ┌───────────────┼────────────────────────────────┐
            │ 10.0.0.0/16   │                                │
            │   ┌───────────┴─────────────┐                  │
            │   │ public  10.0.1.0/24     │  internet zone   │
            │   │  internet gateway, NAT, │                  │
            │   │  WireGuard gateway      │                  │
            │   └───────────┬─────────────┘                  │
            │               │ routed inside the network      │
            │   ┌───────────┴─────────────┐                  │
            │   │ mgmt    10.0.2.0/24     │  private zone    │
            │   │  splunk, win, dc, ...   │  out through NAT │
            │   └─────────────────────────┘                  │
            └────────────────────────────────────────────────┘
```

- Servers on the **private** segment have no public address. They reach the internet through NAT, so they can download software. Nothing on the internet can reach them.
- The **WireGuard gateway** has a public address on the internet segment. Your machine connects to it, and from there to every address in the network.
- A server that must be reachable from the internet, such as the Matomo server in `ar_aws_dfir_lab_bengal_seo`, gets an interface with `public: true` on the internet segment.

The [Network reference](reference/network.md) describes zones, segments, gateways, and filters in detail.

## The WireGuard gateway

Attack Range adds a WireGuard gateway to every AWS, Azure, and GCP range. It is a small Ubuntu 22.04 server (`t3.small` on AWS, `Standard_B2s` on Azure, `e2-small` on GCP) on the first segment that has an internet gateway. Your template doesn't declare it. Its documents live in [`attack_range_infrastructure/config/wireguard/`](../attack_range_infrastructure/config/wireguard).

### Why a VPN

- Ansible configures servers on private segments, which only the gateway can reach.
- You use the lab, such as Splunk Web, RDP, or SSH, at private addresses without exposing them to the internet.
- The containers of the Docker setup reach the lab through your machine's tunnel. Nothing extra is needed.

### How a build uses it

1. Terraform creates the gateway with the rest of the range.
2. Ansible connects to the gateway's public address over SSH with the range key and installs WireGuard.
3. Attack Range fetches your client configuration, writes it to `ranges/<id>/wireguard/client.conf`, and the range waits in `wait_for_vpn`.
4. You import the configuration into the WireGuard app and turn the tunnel on.
5. The build continues. It checks that the tunnel reaches the gateway, then provisions the servers at their private addresses.

`update` and `provision` reuse the existing configuration. When the tunnel is down, they ask you to turn it on.

### The client configuration

```ini
[Interface]
PrivateKey = ...
Address = 10.255.255.2/32

[Peer]
PublicKey = ...
AllowedIPs = 10.0.0.0/16
Endpoint = 203.0.113.25:51820
```

- **AllowedIPs** is the range's address space, so only lab traffic goes through the tunnel. Your other traffic is unaffected.
- **Address** comes from a small tunnel network that doesn't overlap the range: `10.255.255.0/24`, or `172.31.255.0/24`, `192.168.255.0/24`, or `100.64.255.0/24` if it would. The gateway takes the first address and you take the second. Shares get the following ones.
- **Endpoint** is the gateway's public address and UDP port 51820.

Use the [official WireGuard clients](https://www.wireguard.com/install/) on macOS, Windows, Linux, iOS, and Android. You can import the same configuration on several of your own devices, but only one of them can be connected at a time. Give other people their own configuration with [`share`](sharing.md).

> [!TIP]
> Two ranges with the same address space can't both be connected at once, because their AllowedIPs overlap. Turn one tunnel off before you turn the other on.

## The perimeter

The perimeter is the list of outside addresses that may enter the range. It applies to the internet-facing segments and to the WireGuard gateway:

- The gateway accepts WireGuard (UDP 51820) and SSH (TCP 22) only from perimeter addresses. Without a perimeter, it accepts them from anywhere.
- On internet segments, every filter rule's outside sources are narrowed to the perimeter. A web server whose filter allows `0.0.0.0/0` on port 443 then admits only perimeter addresses.
- Private segments keep their rules as written.

The bundled templates set the perimeter to `0.0.0.0/0`. To restrict it to your own address:

```bash
# when building
attack-range build templates/aws/ar_aws_splunk_windows \
  --set 'ar.spec.perimeter={sources: [198.51.100.4/32]}'

# on a range that already runs
attack-range update change <RANGE_ID> --set 'ar.spec.perimeter={sources: [198.51.100.4/32]}'
```

In the web console, use **Who can reach the lab** in the build form, or the **Perimeter** card on the range page. A perimeter change only runs Terraform. Servers are not provisioned again.

> [!NOTE]
> The perimeter is a list of prefixes in the template's `Network` document. `ar` is the network's name in the bundled templates. Use your network's name in your own templates. See [Perimeter](reference/network.md#perimeter).

## Steering traffic through an appliance

A `routes` entry sends traffic from a segment to a server, for example a firewall, instead of the cloud's router. The Cisco lab uses it to send the inside segment's internet traffic through the FTD:

```yaml
routes:
  - from: inside
    prefix: 0.0.0.0/0
    via: 10.0.5.21        # the FTD's inside interface
```

Attack Range turns on IP forwarding for the interface that owns that address: `source_dest_check: false` on AWS, `ip_forwarding_enabled` on Azure, `can_ip_forward` on GCP. VMware bindings don't support routes. See [Routes](reference/network.md#routes).

## VMware

A VMware range uses port groups that already exist, and creates no gateway, NAT, or firewall. The machine that runs Attack Range must reach the servers' addresses directly. Public addresses, routes, and tags are not supported. See [NetworkBinding: VMware](reference/network-binding.md#vmware).
