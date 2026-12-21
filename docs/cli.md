[Docs](README.md)

# CLI reference

Run the CLI with `uv run attack-range` from a clone, or with `docker compose run --rm cli` from the `docker` folder. The examples below use the short form `attack-range`.

```text
attack-range build TEMPLATE                   register a new range from a template and create it
attack-range update add RANGE_ID PATH         merge new or changed documents and apply them
attack-range update change RANGE_ID [PATH]    apply edits to documents already in the range
attack-range update remove RANGE_ID FILES     remove config files and apply the result
attack-range provision RANGE_ID SERVER...     run the Ansible roles of servers again
attack-range share RANGE_ID NAME --source IP  give someone their own WireGuard configuration
attack-range unshare RANGE_ID NAME            revoke a share
attack-range stop RANGE_ID                    stop whatever runs for the range
attack-range destroy RANGE_ID                 remove all infrastructure of the range
attack-range list                             show the ranges and their state
attack-range get RANGE_ID                     show one range
attack-range init                             set the user name and password, print a new API key
attack-range upload azure VHD --region R      upload a disk image to Azure
attack-range upload list                      show uploaded images
attack-range upload delete IMAGE              delete an uploaded image
```

`RANGE_ID` is the full id that `build` and `list` print.

## build

```bash
attack-range build aws/ar_aws_splunk_windows
attack-range build my-lab --name detection-test --set 'ar.spec.perimeter={sources: [198.51.100.4/32]}'
```

Registers a new range under a fresh id, copies the template into the range folder, and creates it. A new range is always built from a template, never from an arbitrary path. `TEMPLATE` is the name of a bundled template, as `provider/name` (or just `name` when it is unique), or of a template saved in `~/.attack_range/templates/<name>/`, either with the web console, `POST /templates`, or by copying a template folder there. See [Writing a template](templates.md#writing-a-template).

On AWS, Azure, and GCP, the build stops in `wait_for_vpn` and prints a WireGuard client configuration. Import it into the WireGuard app, turn the tunnel on, and press Enter. The configuration is also written to `ranges/<id>/wireguard/client.conf`.

When the build finishes, the CLI prints the id and the private and public address of every server.

| Option | Meaning |
|---|---|
| `--name NAME` | Name stored for the range. Without it, the template's network name is used. Cloud resources keep the network name either way. 1 to 63 lowercase letters, digits, or hyphens. |
| `--set NAME.PATH=VALUE` | Replace a field before building. See [Replacing fields with --set](#replacing-fields-with---set). Repeatable. |
| `--local-state` | Keep the Terraform state in the range folder instead of S3, Azure Blob Storage, or Cloud Storage. Later commands on this range use the same choice. |

`build` always runs `terraform` from your `PATH`.

## update

`update` changes a range that already exists. Terraform applies only the difference, and Ansible runs again only for servers whose `Server` or `ServerBinding` document was added or changed. When nothing changed, Terraform doesn't run.

On AWS, Azure, and GCP, `update` keeps the existing WireGuard configuration. If the tunnel doesn't reach the gateway, it asks you to turn it on.

### update add

```bash
attack-range update add <RANGE_ID> extra_server/
```

Merges documents into the range. A document with the same kind and name as one in the range replaces it. A document that isn't in the range yet is added. Documents that `PATH` doesn't mention stay as they are. Content folders of managed services at `PATH` are copied again.

### update change

```bash
attack-range update change <RANGE_ID> templates/aws/ar_aws_splunk_windows/win.server.yaml
attack-range update change <RANGE_ID> --set 'win-aws.spec.aws.instanceType=t3.xlarge'
```

Applies a modified file or folder. Every document in it must already be in the range. With `--set` and no `PATH`, it edits the range's stored documents in place. That way you can change a field without editing a file.

### update remove

```bash
attack-range update remove <RANGE_ID> win.server.yaml,win.server-binding.aws.yaml
```

Deletes config files from the range and applies the result. `FILES` is a comma-separated list of file names as `get` shows them. A server and its binding are removed together. Neither can be removed alone.

| Option | Commands | Meaning |
|---|---|---|
| `--set NAME.PATH=VALUE` | `add`, `change` | Replace a field. Repeatable. |
| `--terraform BIN` | all | Terraform binary. Default: `terraform`. |

## Replacing fields with --set

`--set` replaces one field of one document before the command runs, without editing the template.

```text
--set NAME.PATH=VALUE
```

- `NAME` is the document's `metadata.name`. `*` means every document of the chosen provider that has the field.
- `PATH` is the field, such as `spec.location` or `spec.azure.imageId`.
- `VALUE` is YAML, so you can write a list or a mapping.

```bash
--set '*.spec.location=us-east-1'                          # move every binding to another region
--set 'splunk-aws.spec.aws.instanceType=t3.2xlarge'        # a bigger Splunk server
--set 'ar.spec.perimeter={sources: [198.51.100.4/32]}'     # only this address may reach the lab
--set 'fmc-azure.spec.azure.imageId=/subscriptions/.../images/fmc'
```

## provision

```bash
attack-range provision <RANGE_ID> win splunk
```

Runs the Ansible roles of the named servers again, with the documents and infrastructure as they are. Use it after you fix a role, or when a server's provisioning failed. The range must be `built` or `build_failed`, and each server must already have an address. The range becomes `built` only when no server's last provisioning failed.

## share and unshare

```bash
attack-range share <RANGE_ID> alice --source 198.51.100.4
attack-range share <RANGE_ID> bob --anywhere
attack-range unshare <RANGE_ID> alice
```

`share` gives someone their own WireGuard configuration for a built AWS, Azure, or GCP range. If the perimeter doesn't admit their address yet, `share` adds it. `unshare` revokes the configuration. See [Sharing a range](sharing.md).

| Option | Command | Meaning |
|---|---|---|
| `--source IP` | `share` | Public address or prefix they connect from. `0.0.0.0` means anywhere. |
| `--anywhere` | `share` | Same as `--source 0.0.0.0/0`. |
| `--keep-source` | `unshare` | Leave the perimeter as it is, even if the share opened it. |
| `--terraform BIN` | both | Terraform binary. |

## stop

```bash
attack-range stop <RANGE_ID>
```

Stops the build, update, share, provision, or destroy that runs for the range. It works whether the command runs in another terminal or in the API. Nothing is destroyed:

- a range that is `building` or `wait_for_vpn` becomes `build_failed`
- a range that is `destroying` becomes `destroy_failed`

Both get the error `stopped`. The running command starts no further Terraform or Ansible process, and its running processes are stopped. Servers that wait for a stopped server don't start. Afterwards, run `update change <RANGE_ID> PATH` or `provision` to continue, or `destroy` to clean up.

## destroy

```bash
attack-range destroy <RANGE_ID>
attack-range destroy <RANGE_ID> --yes --force
```

Removes all infrastructure of the range, including its EC2 key pair, and then deletes the range folder. It asks for confirmation.

| Option | Meaning |
|---|---|
| `-y`, `--yes` | Skip the confirmation. Required when not running in a terminal. |
| `--force` | Also destroy a range that is still `building` or `destroying`. Stops its Terraform, Ansible, and SSH processes first. |
| `--terraform BIN` | Terraform binary. |

A failed destroy can be run again. A range in `build_failed` or `wait_for_vpn` can be destroyed without `--force`.

## list and get

```bash
attack-range list            # ranges that are not destroyed
attack-range list --all      # include destroyed ranges still on disk
attack-range get <RANGE_ID>
```

`get` prints the range record, the network, the servers and their addresses, the managed services, the WireGuard endpoint and shares, the config files, the result of each server's last provisioning, and the history of the range's states.

`list`, `build`, and `destroy` also tidy up. They delete destroyed ranges that are still on disk and mark ranges that have been `building` for more than 120 minutes as `build_failed`. They say so on stderr.

## init

```bash
attack-range init
```

Asks for a user name and password, stores both in `config.yaml`, and prints a new API key. Run it again to replace all three. It refuses while any range is `built`. See [User name and password](concepts.md#user-name-and-password).

Outside a terminal, write `user_name` and `password` into `config.yaml` yourself before you run a command.

## upload

```bash
attack-range upload azure custom_images/azure/fmc.vhd.bz2 --region westeurope
attack-range upload list
attack-range upload delete <IMAGE> --yes
```

Uploads a disk image and creates an Azure managed image from it. See [Custom images](images.md).

| Option | Command | Meaning |
|---|---|---|
| `--region REGION` | `azure` | Azure region, for example `westeurope`. Required. |
| `--os-type Linux\|Windows` | `azure` | Default `Linux`. |
| `--generation V1\|V2` | `azure` | Hyper-V generation. Default `V1`. |
| `--yes` | `delete` | Skip the confirmation. |

## Environment variables

| Variable | Meaning |
|---|---|
| `ATTACK_RANGE_HOME` | Home folder. Default `~/.attack_range`. |
| `ATTACK_RANGE_STATE_*` | Terraform state location, see [Terraform](terraform.md). |
| `AWS_PROFILE`, `AWS_*` | AWS credentials and profile |
| `ARM_SUBSCRIPTION_ID`, `ARM_*` | Azure subscription and credentials |
| `GOOGLE_APPLICATION_CREDENTIALS`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_PROJECT` | GCP credentials (otherwise Application Default Credentials from gcloud) and project |
