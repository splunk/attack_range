[Docs](README.md)

# Sharing a range

You can let other people into a built AWS, Azure, or GCP range. Each person gets their own WireGuard configuration, so you can revoke one person's access without affecting anyone else.

## Share

```bash
attack-range share <RANGE_ID> alice --source 198.51.100.4
```

- `NAME` (`alice`) identifies the share. Use lowercase letters, digits, and hyphens.
- `--source` is the public address or prefix the person connects from, such as `198.51.100.4` or `198.51.100.0/24`. To find their address, they can visit a site like `ifconfig.me`. `--anywhere`, or `--source 0.0.0.0`, means `0.0.0.0/0`.

What happens:

1. If the [perimeter](networking.md#the-perimeter) doesn't admit that address yet, Attack Range adds it and Terraform applies the change. If the perimeter already admits it, for example because it is `0.0.0.0/0`, this step is skipped.
2. Ansible adds a WireGuard peer for `alice` on the gateway, with its own key pair and tunnel address.
3. The client configuration is written to `ranges/<id>/wireguard/peers/alice.conf`.

Send that file to the person over a private channel, because it holds their private key. They import it into their WireGuard app.

> [!NOTE]
> The gateway restarts WireGuard while it adds or removes a peer, so connected tunnels drop for a moment.

`get` lists every share. In the web console, the **Shared access** card on the range page does the same: enter a name and their public address, then download or copy the configuration.

## Revoke

```bash
attack-range unshare <RANGE_ID> alice
```

This removes the peer and deletes its keys on the gateway. The configuration you handed out stops working, even if you share the range under the same name again later.

If the share added its address to the perimeter and no other share uses that address, `unshare` removes it again. `--keep-source` leaves the perimeter as it is.

## When something fails

A share or unshare whose gateway step fails leaves the range in `build_failed`. The next successful share or unshare returns it to `built`. The peer list is written only after the gateway accepted the change, so a failed share leaves no half-made share behind.

## What shared users can do

A shared configuration reaches every address in the range's address space, just like yours. Give people the logins they need: the services on the range page show the user names, and by default every server uses your password. Consider building a range you plan to share with a password you don't use elsewhere.
